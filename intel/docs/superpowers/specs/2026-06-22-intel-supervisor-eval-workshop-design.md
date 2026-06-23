# Intel Workshop — Genie → Supervisor → Eval Extension

**Date:** 2026-06-22
**Owner:** Chandhana Padmanabhan
**Audience:** Intel (2-hour hands-on workshop)

## Goal

Take the shipped `eric-begg_data/intel-workshop` bundle — which deploys the ERP data,
13 metric views, and **one** golden-reference Genie space (Supply Chain Operations) — and
extend it with the part the README says "participants build during the workshop": a **second
Genie space**, a **Multi-Agent Supervisor**, and a **progressive evaluation** notebook.

The customer found evaluation hard. The eval notebook must teach it in two passes:
**easy/trace-first first, rigorous/scored second** — so the "aha" comes from *seeing* an
MLflow trace before reading any scorer code.

## Source material

- **Base bundle (clone target):** `https://github.com/eric-begg_data/intel-workshop`
  — ERP (BUs CCG/DCAI/NEX; Sales, Supply Chain, Finance), bronze→silver→gold→`mv_*` metric
  views, Schema Map dashboard, **Genie Space 1: Supply Chain Operations** with 19 validated
  benchmark Q/expected-SQL pairs in `fixtures/eval/supply_chain_ground_truth.json`.
- **Pattern repo:** `RamVegiraju/databricks-samples/.../AgentBricks/ManagedSupervisor`
  (notebooks 03 supervisor, 04 evaluate) — adapt, don't copy verbatim.
- **Tuning doc:** `https://docs.databricks.com/aws/en/generative-ai/agent-bricks/multi-agent-supervisor`.
- **Reuse:** the older local `workshop/genie_supervisor_workshop` bundle for scorer/benchmark code.

## Decisions (locked)

| Decision | Choice |
|---|---|
| Clone location | `intel/intel-workshop/` (sibling of `intel/workshop/`); base bundle kept intact |
| 2nd Genie space | **Procurement & Suppliers** — same supply-chain domain, *different data* |
| Notebook placement | `bundles/intel_workshop/src/notebooks/` as `12_`, `13_`, `14_` |
| Eval approach | **Progressive**: Part A trace-first (approved), Part B rigorous scored |
| Scope | genie → supervisor → eval → **Streamlit chat app** (no scale/Databricks One finale) |
| App | **Streamlit** Databricks App, chat UI pointed at the supervisor serving endpoint |
| Deploy | **Live on a NEW FEVM** (Chandhana provisions via go/fevm, profile `fevm-intel`) — deploy the extended bundle + app and validate end-to-end. Build is workspace-agnostic and proceeds first; deploy happens once the FEVM + profile exist. |

## Architecture

```
intel/intel-workshop/                         (cloned, base kept intact)
  bundles/intel_workshop/
    src/notebooks/
      00..11  (shipped)         → data + metric views + Space 1 (Supply Chain Operations)
      12_create_genie_procurement.py   NEW   → Genie Space 2: Procurement & Suppliers
      13_supervisor_agent.py            NEW   → Multi-Agent Supervisor over both spaces
      14_evaluate_supervisor.py         NEW   → progressive eval (Part A + Part B)
    resources/jobs.yml         → add intel_workshop_supervisor job (12 → 13 → 14)
    resources/app.yml          NEW   → Databricks App resource (supervisor_chat)
  app/                          NEW   → Streamlit chat app
    app.py                            → chat UI calling the supervisor endpoint
    app.yaml                          → command + serving-endpoint resource binding
    requirements.txt
  fixtures/eval/
    supply_chain_ground_truth.json    (shipped, 19 pairs — reused by 14)
    procurement_ground_truth.json     NEW   → ground truth for Space 2
  WORKSHOP_FLOW.md             NEW   → 2-hour runbook tying it together
```

### Notebook 12 — Create the Procurement & Suppliers Genie space
- Mirrors the shipped `06_configure_genie_space.py` pattern (idempotent upsert by title via a
  `_genie_config` table; plain-hyphen title; no `title` on PATCH).
- **Grounding (the objects Space 1 deliberately excludes):** `mv_supplier_otd` (supplier grain),
  capacity (site/BU grain), `bronze_purchase_order`, `bronze_supplier`, `dim_plant_site`, plus
  the in-space PO⋈supplier/site join.
- Ships its own instruction block, example SQL, filters, sample questions, and benchmark
  questions written to the space's Benchmarks tab + `procurement_ground_truth.json`.
- Widgets (no defaults, for portability): `catalog`, `schema`, `warehouse_id`, `space_name`.

### Notebook 13 — Multi-Agent Supervisor
- AgentBricks SDK: `w.supervisor_agents.create_supervisor_agent(...)` then
  `create_tool(tool_type="genie_space", ...)` for each space (per RamVegiraju 03).
- Discovers both space IDs by title (fail loudly if Space 1 / Space 2 missing).
- **Tuning per the multi-agent-supervisor doc:** each tool gets a sharp, *non-overlapping*
  `description` (the spaces sound similar — "operations" vs "procurement/suppliers" — so
  descriptions are the key routing lever); supervisor `instructions` cover routing rules,
  cross-domain synthesis, and clarification behavior.
- Derives endpoint name `mas-<id8>-endpoint`, polls until READY, smoke-tests one question.

### Notebook 14 — Progressive evaluation
**Part A — trace-first (easy):**
- `mlflow.openai.autolog()` + `mlflow.set_experiment(...)`; ask 3-4 questions live.
- Open the MLflow **Traces UI**; read the trace tree to see routing/answer. No scorer code yet.
- **Explicitly explain the managed-supervisor trace shape:** tools execute server-side → a single
  `CHAT_MODEL` span, **no `TOOL` spans** → routing is read from `response.output` function_call
  items, not from spans. (This is why built-in `ToolCallCorrectness` does not apply.)

**Part B — rigorous (scored):**
- Eval dataset built from `supply_chain_ground_truth.json` + `procurement_ground_truth.json`,
  each record `{inputs:{question}, expectations:{expected_tool, expected_facts/expected_sql, category}}`.
  Optionally persist as a **versioned UC eval dataset** (`mlflow.genai.datasets`).
- Scorers: (1) `@scorer routing_correctness` (deterministic, parses `response.output`),
  (2) `Correctness` grounded on `expected_facts`, (3) a `make_judge` answer-quality judge
  (model `databricks:/databricks-claude-sonnet-4` or current default).
- `predict_fn(question)` (unpacked kwarg), `QUESTION_DELAY_SECONDS` to dodge Genie rate limits.
- **Two named runs** — `v1_baseline` and `v2_tuned` (after a description/instruction tweak) — so
  the Evaluation UI shows the before/after lift. This is the core teaching payoff.

### App — Streamlit chat on the supervisor
- `app/app.py`: minimal Streamlit chat UI. Calls the supervisor serving endpoint via the
  OpenAI-compatible Responses API (`client.responses.create(model=ENDPOINT_NAME, ...)`),
  endpoint injected from the app's serving-endpoint resource (no token hardcoding).
- `app/app.yaml`: `command: ["streamlit", "run", "app.py"]` + a `serving-endpoint` resource
  binding the `mas-*-endpoint` (app service principal needs `CAN_QUERY` on it).
- Deployed as a Databricks App resource (`resources/app.yml`, app name `supervisor_chat`) so it
  ships with the bundle. Endpoint name passed via app config/env, defaulting to the discovered
  `mas-<id8>-endpoint`.

### Job
`resources/jobs.yml` gains `intel_workshop_supervisor`: `genie_procurement(12) → supervisor(13)
→ evaluate(14)`, serverless, `max_concurrent_runs: 1`, params threaded from bundle vars. The
shipped `intel_workshop_build` / `intel_workshop_genie` jobs are unchanged.

## MLflow eval best-practices applied (vs. the RamVegiraju 04 baseline)

| Gap in RV 04 | Fix here |
|---|---|
| Only routing checked, not answer correctness | Add `Correctness` grounded on `expected_facts`/SQL from the shipped ground truth |
| Ephemeral inline dataset | Drive from versioned `*_ground_truth.json`; optional UC eval dataset |
| Single run, no regression view | Named `v1_baseline` vs `v2_tuned` runs |
| Trace limitation glossed over | Part A explains single-span managed-supervisor traces explicitly |
| Correct API mechanics | Kept: `mlflow.genai.evaluate()`, nested inputs/expectations, kwarg `predict_fn`, `@scorer`, `make_judge`, `databricks:/` model format, `autolog` |

Out of scope (deliberate): MemAlign judge alignment and production monitoring — named as
"next steps" in the runbook, not built (keeps the 2-hour session focused).

## Deliverables

1. `intel/intel-workshop/` cloned, base intact.
2. `12_create_genie_procurement.py`, `13_supervisor_agent.py`, `14_evaluate_supervisor.py`.
3. `fixtures/eval/procurement_ground_truth.json`.
4. `intel_workshop_supervisor` job in `resources/jobs.yml`.
5. Streamlit chat app (`app/`) + `resources/app.yml`.
6. `WORKSHOP_FLOW.md` — 2-hour runbook (deploy base → build Space 2 → supervisor → eval A/B → app).

## Success criteria

- `databricks bundle validate` passes on the extended bundle.
- Notebooks are idempotent and portable (required widgets, no baked-in workspace IDs).
- A participant can: deploy base → run 12/13/14 → ask the supervisor a procurement question and
  an operations question and see correct routing → open the MLflow Traces UI → see the
  `v1_baseline` vs `v2_tuned` lift in the Evaluation UI.
- **Live on FEVM (validated by Chandhana's run, not just authored):** bundle deploys; the
  `intel_workshop_supervisor` job runs 12→13→14 green; Space 2 answers a procurement question;
  the supervisor routes correctly; the eval run shows the v1→v2 lift; the Streamlit app is
  reachable and returns a routed answer end-to-end.

## Risks / open items

- The exact AgentBricks supervisor SDK surface (`supervisor_agents`, `Tool`, `GenieSpace`) must be
  verified against the installed SDK version at build time (RV 03 is the reference).
- Procurement space grounding must be confirmed against the deployed schema's actual object names
  (`mv_supplier_otd`, capacity view, PO/supplier tables) before writing example SQL.
- Eval is author-only; live validation happens on Chandhana's workspace before the session.
