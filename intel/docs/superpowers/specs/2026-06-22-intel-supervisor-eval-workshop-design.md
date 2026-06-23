# Intel Workshop — Genie → Supervisor → Eval Extension

**Date:** 2026-06-22
**Owner:** Chandhana Padmanabhan
**Audience:** Intel (2-hour hands-on workshop)

## Goal

Take the shipped `eric-begg_data/intel-workshop` bundle — which deploys the ERP data,
13 metric views, and **one** golden-reference Genie space (Supply Chain Operations) — and
extend it with the part the README says "participants build during the workshop": a **Knowledge
Assistant** (the second sub-agent), a **Multi-Agent Supervisor** that **routes** between the Genie
space and the KA, and a **progressive evaluation** notebook.

The second sub-agent is a Knowledge Assistant (not a second Genie space) on purpose: the shipped
Supply Chain Genie space already covers supplier/procurement/capacity, so a second Genie space
would overlap it and give the supervisor no clean routing decision. A KA answers over
**unstructured documents** while Genie answers over **structured SQL** — distinct tool types →
crisp routing and two Agent Bricks primitives taught instead of one.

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
| 2nd sub-agent | **Knowledge Assistant** over a synthesized supply-chain doc corpus (replaces the idea of a 2nd Genie space — avoids overlap with the shipped Supply Chain space) |
| KA documents | **Synthesized** (~6–10 PDFs: supplier contracts, procurement/quality policy, product briefs, SC playbook) into a UC Volume |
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
      00..11  (shipped)         → data + metric views + the Supply Chain Genie space
      12_create_knowledge_assistant.py NEW   → synth docs → UC Volume → Knowledge Assistant
      13_supervisor_agent.py            NEW   → Multi-Agent Supervisor routing Genie + KA
      14_evaluate_supervisor.py         NEW   → progressive eval (Part A + Part B)
    resources/jobs.yml         → add intel_workshop_supervisor job (12 → 13 → 14)
    resources/app.yml          NEW   → Databricks App resource (supervisor_chat)
  app/                          NEW   → Streamlit chat app
    app.py                            → chat UI calling the supervisor endpoint
    app.yaml                          → command + serving-endpoint resource binding
    requirements.txt
  fixtures/eval/
    supply_chain_ground_truth.json    (shipped, 19 pairs — Genie-routed questions for 14)
    knowledge_ground_truth.json       NEW   → KA-routed + cross questions for 14
  WORKSHOP_FLOW.md             NEW   → 2-hour runbook tying it together
```

### Notebook 12 — Synthesize docs + create the Knowledge Assistant
- **Generate a small doc corpus** (~6–10 PDFs) in the Intel supply-chain domain — e.g. supplier
  contracts (incl. OTD/qualification clauses), a procurement & supplier-quality policy, product
  briefs (CCG/DCAI/NEX), a supply-chain escalation playbook — written into a UC Volume
  `/Volumes/<catalog>/<schema>/ka_docs`. Uses the unstructured-PDF-generation pattern; seeded so
  content references the same products/suppliers/sites as the structured data (so cross questions
  are coherent).
- **Create the Knowledge Assistant (Agent Bricks)** pointed at that Volume; idempotent by name.
- Ships a handful of doc-grounded benchmark questions → `knowledge_ground_truth.json` (questions
  whose answers live in the docs, e.g. "What OTD threshold triggers a supplier review per policy?").
- Widgets (no defaults, for portability): `catalog`, `schema`, `ka_name`, `docs_volume`.

### Notebook 13 — Multi-Agent Supervisor (routing)
- AgentBricks SDK: `w.supervisor_agents.create_supervisor_agent(...)` then `create_tool(...)` for
  **each sub-agent** — a `genie_space` tool (the shipped Supply Chain space, discovered by title)
  and a Knowledge-Assistant tool (discovered by name). Fail loudly if either is missing.
- **Routing tuning per the multi-agent-supervisor doc** — this is the core lesson:
  - Genie tool `description`: structured metrics/SQL — yield, capacity, inventory, fulfillment,
    supplier OTD **numbers**, "how many / which / trend / rank".
  - KA tool `description`: **policies, contracts, procedures, definitions** — "what's our policy",
    "what does the contract say", "how do we handle".
  - Supervisor `instructions`: route data/metric questions → Genie, document/policy questions →
    KA, cross questions → query both and synthesize; ask for clarification when ambiguous.
- Derives endpoint name `mas-<id8>-endpoint`, polls until READY, smoke-tests one question per route.

### Notebook 14 — Progressive evaluation
**Part A — trace-first (easy):**
- `mlflow.openai.autolog()` + `mlflow.set_experiment(...)`; ask 3-4 questions live.
- Open the MLflow **Traces UI**; read the trace tree to see routing/answer. No scorer code yet.
- **Explicitly explain the managed-supervisor trace shape:** tools execute server-side → a single
  `CHAT_MODEL` span, **no `TOOL` spans** → routing is read from `response.output` function_call
  items, not from spans. (This is why built-in `ToolCallCorrectness` does not apply.)

**Part B — rigorous (scored):**
- Eval dataset built from `supply_chain_ground_truth.json` (Genie-routed) +
  `knowledge_ground_truth.json` (KA-routed + a couple cross questions), each record
  `{inputs:{question}, expectations:{expected_tool, expected_facts, category}}` where
  `expected_tool ∈ {genie, knowledge_assistant, both}`. Optionally persist as a **versioned UC
  eval dataset** (`mlflow.genai.datasets`).
- Scorers: (1) `@scorer routing_correctness` (deterministic, parses `response.output` — did it
  route to Genie vs KA vs both as expected?), (2) `Correctness` grounded on `expected_facts`,
  (3) a `make_judge` answer-quality judge (model `databricks:/databricks-claude-sonnet-4` or
  current default).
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
`resources/jobs.yml` gains `intel_workshop_supervisor`: `knowledge_assistant(12) → supervisor(13)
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
2. `12_create_knowledge_assistant.py`, `13_supervisor_agent.py`, `14_evaluate_supervisor.py`.
3. Synthesized doc corpus (PDF generator notebook output → UC Volume) + `fixtures/eval/knowledge_ground_truth.json`.
4. `intel_workshop_supervisor` job in `resources/jobs.yml`.
5. Streamlit chat app (`app/`) + `resources/app.yml`.
6. `WORKSHOP_FLOW.md` — 2-hour runbook (deploy base → build KA → supervisor (routing) → eval A/B → app).

## Success criteria

- `databricks bundle validate` passes on the extended bundle.
- Notebooks are idempotent and portable (required widgets, no baked-in workspace IDs).
- A participant can: deploy base → run 12/13/14 → ask the supervisor a **data** question (→ Genie)
  and a **policy/contract** question (→ KA) and see correct routing → open the MLflow Traces UI →
  see the `v1_baseline` vs `v2_tuned` routing/quality lift in the Evaluation UI.
- **Live on FEVM (validated by Chandhana's run, not just authored):** bundle deploys; the
  `intel_workshop_supervisor` job runs 12→13→14 green; the KA answers a policy question from the
  docs; the supervisor routes Genie-vs-KA correctly; the eval run shows the v1→v2 lift; the
  Streamlit app is reachable and returns a routed answer end-to-end.

## Risks / open items

- The exact AgentBricks SDK surface for the **supervisor** (`supervisor_agents`, `Tool`,
  `GenieSpace`) and for **creating/attaching a Knowledge Assistant** must be verified against the
  installed SDK version at build time (RV 03 is the supervisor reference; the agent-bricks skill
  is the KA reference). KA tool attachment type (agent endpoint vs KA-specific tool) confirmed there.
- KA ingestion is asynchronous — notebook 12 must poll until the KA has indexed the docs before
  the supervisor (13) is wired to it.
- Synthesized docs must reference the same products/suppliers/sites as the structured data so
  cross-domain questions are coherent.
- Live validation happens on the new FEVM once provisioned (profile `fevm-intel`).
