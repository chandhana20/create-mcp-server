# Intel Workshop — Genie → Supervisor → Eval Extension Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend the cloned `intel-workshop` bundle with a Knowledge Assistant, a Multi-Agent Supervisor that routes between the shipped Supply Chain Genie space and the KA, a progressive MLflow eval notebook, a Streamlit chat app, and a 2-hour runbook — then deploy and validate end-to-end on a new FEVM.

**Architecture:** Three new bundle notebooks (`12` KA, `13` supervisor, `14` eval) + a job chain + a Streamlit app, added inside the cloned base bundle without modifying the shipped `00–11` / `06` artifacts. Agent Bricks are created with the Databricks Agent Bricks REST/SDK surface (semantics mirror the `manage_ka` / `manage_mas` tools); the supervisor routes structured questions to Genie and document/policy questions to the KA. Eval is trace-first then scored, with named baseline-vs-tuned runs.

**Tech Stack:** Databricks Asset Bundles, Databricks SDK (`databricks-sdk`), Agent Bricks (KA + Supervisor), Genie Conversation/serialized-space API, MLflow 3 GenAI (`mlflow.genai.evaluate`, `@scorer`, `make_judge`), Streamlit, `reportlab` (PDF synth), OpenAI-compatible Responses API for the supervisor endpoint.

## Global Constraints

- **Portability:** new notebooks take required widgets with NO baked-in workspace defaults — `catalog`, `schema`, and (where used) `warehouse_id`, `ka_name`, `docs_volume`. Same rule as the shipped bundle (`databricks.yml` has no default for `catalog`/`schema`/`warehouse_id`/`run_user`).
- **Idempotency:** every new notebook is safe to re-run (KA/MAS via create-or-update by name; ground-truth load re-binds `${catalog}`/`${schema}` tokens).
- **Do NOT modify** the shipped `00–11`, `06_configure_genie_space.py`, `07_data_dictionary.py`, `databricks.yml` `variables`, or the shipped `intel_workshop_build` / `intel_workshop_genie` jobs. Add only.
- **ASCII titles/names** for Agent Bricks (Genie create API drops instructions on non-ASCII titles — see shipped `06` note). Names are sanitized (spaces → underscores).
- **MLflow eval mechanics (verbatim from GOTCHAS):** use `mlflow.genai.evaluate()` (not `mlflow.evaluate()`); data records are `{"inputs": {...}, "expectations": {...}}`; `predict_fn` receives **unpacked kwargs**; scorers use `@scorer`; `Correctness` requires `expectations.expected_facts`; judge model format is `databricks:/<endpoint>`; multiple Feedbacks need unique `name`s; valid aggregations are `min,max,mean,median,variance,p90`.
- **Managed-supervisor trace reality:** tools run server-side → a single `CHAT_MODEL` span, NO `TOOL` spans → routing is read from `response.output` `function_call` items, not from spans. Built-in `ToolCallCorrectness` does not apply.
- **Deploy target:** workspace **e2-demo-west** (`https://e2-demo-west.cloud.databricks.com`, `o=2556758628403379`), CLI profile `e2-demo-west`; deploy target `dev`; pass `--var catalog=… --var schema=intel_workshop --var warehouse_id=… --var run_user=chandhana.padmanabhan@databricks.com`. (Reference: the older genie_supervisor_workshop bundle used warehouse `75fd8278393d07eb` on this workspace.)
- Commit after each task. End commit messages with `Co-authored-by: Isaac`.

---

## File Structure

| File | Responsibility |
|---|---|
| `intel/intel-workshop/` | Cloned base bundle (build phase output) |
| `…/bundles/intel_workshop/src/notebooks/12_create_knowledge_assistant.py` | Synthesize PDFs → Volume → create KA → poll ONLINE → exit `{ka_tile_id, endpoint_name}` |
| `…/bundles/intel_workshop/src/notebooks/13_supervisor_agent.py` | Discover Genie space + KA → create supervisor (tuned descriptions/instructions/examples) → poll → smoke-test both routes → exit `{supervisor endpoint}` |
| `…/bundles/intel_workshop/src/notebooks/14_evaluate_supervisor.py` | Part A trace-first; Part B scored eval, v1_baseline vs v2_tuned named runs |
| `…/fixtures/eval/knowledge_ground_truth.json` | KA-routed + cross questions with `expected_tool` + `expected_facts` |
| `…/bundles/intel_workshop/resources/jobs.yml` | ADD `intel_workshop_supervisor` job (12 → 13 → 14) |
| `…/bundles/intel_workshop/resources/app.yml` | NEW Databricks App resource `supervisor_chat` |
| `…/app/app.py`, `app.yaml`, `requirements.txt` | Streamlit chat UI on the supervisor endpoint |
| `…/WORKSHOP_FLOW.md` | 2-hour facilitation runbook |

---

## Task 1: Clone the base bundle and establish a baseline

**Files:**
- Create: `intel/intel-workshop/` (clone)

- [ ] **Step 1: Clone into the intel repo**

```bash
cd /Users/chandhana.padmanabhan/claude-project/intel
git clone https://github.com/eric-begg_data/intel-workshop intel-workshop
```

- [ ] **Step 2: Confirm the shipped layout is intact**

```bash
ls intel-workshop/bundles/intel_workshop/src/notebooks/   # expect 00..11, 06, 07, deploy_from_workspace
ls intel-workshop/fixtures/eval/                          # expect supply_chain_ground_truth.json
```
Expected: files present.

- [ ] **Step 3: Validate the unmodified bundle (no deploy)**

```bash
cd intel-workshop/bundles/intel_workshop
databricks bundle validate \
  --var catalog=PLACEHOLDER --var schema=intel_workshop \
  --var warehouse_id=PLACEHOLDER --var run_user=chandhana.padmanabhan@databricks.com
```
Expected: "Validation OK!" (auth/profile warnings are fine; this is a structural check). Append `--profile e2-demo-west` if the CLI requires a profile for validation.

- [ ] **Step 4: Inspect the Finance/Sales metric-view names (needed for ground-truth phrasing later)**

```bash
grep -oE 'CREATE (OR REPLACE )?(VIEW|MATERIALIZED VIEW)?.*mv_[a-z_]+' \
  intel-workshop/fixtures/synthetic_data/schemas/70_metric_views.sql | sort -u
```
Expected: lists the `mv_*` names; note which are supply-chain (used by the Genie space) so KA ground-truth questions stay document-only and don't collide.

- [ ] **Step 5: Commit the clone**

```bash
cd /Users/chandhana.padmanabhan/claude-project/intel
git add intel-workshop
git commit -m "Clone intel-workshop base bundle for supervisor+eval extension

Co-authored-by: Isaac"
```

---

## Task 2: Synthesize the Knowledge Assistant document corpus

A self-contained PDF generator that writes ~8 domain PDFs + companion `*.json` (question/guideline) files into the bundle so they sync to the workspace and load into a Volume at runtime. Content references the SAME products/suppliers/sites as the structured data (Core Ultra 9 285, Xeon 6 9000, Gaudi 3; Substrate Supplier 1; ATM-MY / Assembly-Test (Malaysia)) so cross questions are coherent.

**Files:**
- Create: `intel-workshop/fixtures/ka_docs/generate_ka_docs.py`
- Create (generated, committed): `intel-workshop/fixtures/ka_docs/*.pdf` + `*.json`

**Interfaces:**
- Produces: PDFs + companion JSON in `fixtures/ka_docs/`. The bundle `sync.paths` already includes `../../fixtures`, so they land at `${workspace.file_path}/fixtures/ka_docs` and are copied to the Volume by notebook 12.

- [ ] **Step 1: Write the generator (deterministic, no Databricks needed)**

```python
# intel-workshop/fixtures/ka_docs/generate_ka_docs.py
"""Generate a small Intel supply-chain doc corpus (PDF + companion eval JSON).
Deterministic content. Run locally: `python generate_ka_docs.py` -> writes ./*.pdf and ./*.json.
"""
import json, os
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer

HERE = os.path.dirname(os.path.abspath(__file__))
styles = getSampleStyleSheet()

def _pdf(slug, title, paragraphs):
    doc = SimpleDocTemplate(os.path.join(HERE, f"{slug}.pdf"), pagesize=LETTER)
    flow = [Paragraph(title, styles["Title"]), Spacer(1, 12)]
    for p in paragraphs:
        flow.append(Paragraph(p, styles["BodyText"])); flow.append(Spacer(1, 8))
    doc.build(flow)

def _qa(slug, question, guideline):
    json.dump({"question": question, "guideline": guideline},
              open(os.path.join(HERE, f"{slug}.json"), "w"), indent=2)

DOCS = [
  ("supplier_quality_policy", "Intel Products Supplier Quality & OTD Policy", [
    "Scope: applies to all direct-material suppliers across CCG, DCAI, and NEX business units.",
    "On-Time Delivery (OTD) threshold: a supplier whose monthly OTD falls below 0.90 for two consecutive months is placed on a Supplier Corrective Action (SCAR) review.",
    "Substrate suppliers feeding Assembly-Test (Malaysia) (ATM-MY) are designated critical; an OTD below 0.85 triggers an immediate dual-source evaluation.",
    "Escalation path: Commodity Manager -> Supplier Quality Engineer -> VP Procurement. SCAR must close within 30 days.",
  ], ("supplier_quality_policy",
      "What OTD threshold triggers a supplier review per policy?",
      "Should state OTD below 0.90 for two consecutive months triggers a SCAR review; 0.85 for critical ATM-MY substrate suppliers triggers dual-source evaluation.")),
  ("substrate_supplier_1_contract", "Master Supply Agreement — Substrate Supplier 1", [
    "Parties: Intel Products and Substrate Supplier 1 (commodity: Substrate).",
    "Qualification: supplier must maintain a rolling 12-month OTD of at least 0.92 and a lot-acceptance rate of 99.5%.",
    "Capacity commitment: supplier guarantees 95% of forecasted substrate demand for DCAI Xeon 6 9000 with 8-week lead time.",
    "Penalty clause: sustained OTD below 0.80 permits Intel to reallocate up to 40% of volume without penalty.",
  ], ("substrate_supplier_1_contract",
      "What are the qualification requirements in the Substrate Supplier 1 contract?",
      "Should mention rolling 12-month OTD >= 0.92 and lot-acceptance rate of 99.5%.")),
  # ... (Steps 2 lists the remaining docs)
]

def build():
    for slug, title, paras, (qslug, q, g) in DOCS:
        _pdf(slug, title, paras); _qa(qslug, q, g)
    print(f"wrote {len(DOCS)} PDFs + JSON to {HERE}")

if __name__ == "__main__":
    build()
```

- [ ] **Step 2: Extend `DOCS` to ~8 entries** — add: `procurement_escalation_playbook` (when backlog + low yield co-occur, who decides expedite vs re-source), `core_ultra_9_285_product_brief` (CCG; positioning, premium-bin importance), `xeon_6_9000_product_brief` (DCAI; capacity sensitivity), `gaudi_3_product_brief` (DCAI accelerator), `inventory_doi_guidelines` (target days-of-inventory by stage Raw/WIP/FG), `capacity_overload_runbook` (what to do when utilization_pct > 1.0). Each with a companion question/guideline whose answer is ONLY in the doc (not answerable from metric views).

- [ ] **Step 3: Generate locally and verify**

```bash
cd intel-workshop/fixtures/ka_docs && pip install reportlab --quiet && python generate_ka_docs.py
ls *.pdf *.json | wc -l    # expect ~16 (8 pdf + 8 json)
```
Expected: ~8 PDFs and ~8 JSON files.

- [ ] **Step 4: Commit**

```bash
cd /Users/chandhana.padmanabhan/claude-project/intel
git add intel-workshop/fixtures/ka_docs
git commit -m "Add synthetic KA doc corpus generator + generated PDFs/JSON

Co-authored-by: Isaac"
```

---

## Task 3: Knowledge-Assistant ground-truth fixture

**Files:**
- Create: `intel-workshop/fixtures/eval/knowledge_ground_truth.json`

**Interfaces:**
- Produces: a JSON consumed by notebook 14. Schema mirrors the shipped `supply_chain_ground_truth.json` plus routing fields.

- [ ] **Step 1: Write the fixture** — KA-routed and cross questions, each with `expected_tool` ∈ {`knowledge_assistant`, `both`} and `expected_facts` (the fact list `Correctness` checks). Genie-routed questions are NOT duplicated here — notebook 14 reads them from the shipped `supply_chain_ground_truth.json` and tags them `expected_tool: "genie"`.

```json
{
  "ground_truth": [
    {
      "id": "ka_otd_policy",
      "question": "What OTD threshold triggers a supplier review under our policy?",
      "expected_tool": "knowledge_assistant",
      "category": "policy",
      "expected_facts": [
        "OTD below 0.90 for two consecutive months triggers a SCAR review",
        "0.85 for critical ATM-MY substrate suppliers triggers a dual-source evaluation"
      ]
    },
    {
      "id": "ka_substrate_qual",
      "question": "What are the qualification requirements for Substrate Supplier 1?",
      "expected_tool": "knowledge_assistant",
      "category": "contract",
      "expected_facts": [
        "rolling 12-month OTD of at least 0.92",
        "lot-acceptance rate of 99.5%"
      ]
    },
    {
      "id": "cross_otd_then_policy",
      "question": "Substrate Supplier 1's on-time delivery has been low — what does our policy say we should do?",
      "expected_tool": "both",
      "category": "cross",
      "expected_facts": [
        "the supplier's recent OTD figure comes from the Genie supply-chain data",
        "policy says sustained low OTD triggers a SCAR review / dual-source evaluation"
      ]
    }
  ]
}
```

- [ ] **Step 2: Add ~5 more KA questions** drawn from the docs in Task 2 (inventory DOI targets, capacity overload runbook step, a product-brief positioning question, the escalation playbook decision, the substrate penalty clause). Keep `expected_facts` short and literally present in the docs.

- [ ] **Step 3: Validate JSON**

```bash
python -c "import json;d=json.load(open('intel-workshop/fixtures/eval/knowledge_ground_truth.json'));print(len(d['ground_truth']),'questions')"
```
Expected: ~8 questions.

- [ ] **Step 4: Commit**

```bash
git add intel-workshop/fixtures/eval/knowledge_ground_truth.json
git commit -m "Add KA ground-truth fixture (routing + expected_facts)

Co-authored-by: Isaac"
```

---

## Task 4: Notebook 12 — synthesize-to-Volume + create the Knowledge Assistant

**Files:**
- Create: `intel-workshop/bundles/intel_workshop/src/notebooks/12_create_knowledge_assistant.py`

**Interfaces:**
- Consumes: synced docs at `${workspace.file_path}/fixtures/ka_docs`; widgets `catalog`, `schema`, `ka_name`, `docs_volume`, `fixtures_path`.
- Produces: a UC Volume of docs; a KA; `dbutils.notebook.exit(json.dumps({"ka_tile_id":..., "ka_endpoint":"ka-<id>-endpoint", "ka_name":...}))`. Notebook 13 consumes `ka_name`/`ka_tile_id`.

> **SDK-surface verification (do this first, live, before finalizing code):** the Agent Bricks Python surface for KA creation must be confirmed against the installed SDK on FEVM. Run a probe (`python -c "import databricks.sdk, pkgutil; print([m.name for m in pkgutil.iter_modules(databricks.sdk.service.__path__) if 'agent' in m.name or 'knowledge' in m.name or 'supervisor' in m.name])"`). If a first-class SDK service exists, use it; otherwise call the Agent Bricks REST endpoint the `manage_ka` tool wraps. The code below uses the REST fallback (stable, notebook-portable).

- [ ] **Step 1: Header, widgets, copy docs into a UC Volume**

```python
# Databricks notebook source
# MAGIC %md
# MAGIC # 12 — Create the Supply-Chain Knowledge Assistant
# MAGIC Synthesizes-from-synced PDFs into a UC Volume, then creates an Agent Bricks
# MAGIC Knowledge Assistant over them. Idempotent by name. Polls until ONLINE.

# COMMAND ----------
dbutils.widgets.text("catalog", "")
dbutils.widgets.text("schema", "intel_workshop")
dbutils.widgets.text("ka_name", "Intel Workshop - Supply Chain Knowledge")
dbutils.widgets.text("docs_volume", "ka_docs")
dbutils.widgets.text("fixtures_path", "")  # ${workspace.file_path}/fixtures
import json, os, time, requests
catalog = dbutils.widgets.get("catalog"); schema = dbutils.widgets.get("schema")
ka_name = dbutils.widgets.get("ka_name"); vol = dbutils.widgets.get("docs_volume")
fixtures_path = dbutils.widgets.get("fixtures_path")
assert catalog and fixtures_path, "catalog and fixtures_path are required"
ctx = dbutils.notebook.entry_point.getDbutils().notebook().getContext()
host = ctx.apiUrl().get(); token = ctx.apiToken().get()
H = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

# COMMAND ----------
# MAGIC %md ### 1. Stage docs into a UC Volume
spark.sql(f"CREATE VOLUME IF NOT EXISTS `{catalog}`.`{schema}`.`{vol}`")
vol_path = f"/Volumes/{catalog}/{schema}/{vol}"
src = f"{fixtures_path}/ka_docs"
dbutils.fs.cp(f"file:{src}" if not src.startswith("dbfs:") else src, vol_path, recurse=True)
print("docs in volume:", [f.name for f in dbutils.fs.ls(vol_path)][:20])
```

- [ ] **Step 2: Create-or-update the KA (REST fallback) and capture tile_id**

```python
# COMMAND ----------
# MAGIC %md ### 2. Create-or-update the Knowledge Assistant
# Agent Bricks KA REST surface (mirrors the manage_ka tool semantics).
KA_INSTRUCTIONS = (
    "You answer questions about Intel Products supply-chain POLICIES, supplier CONTRACTS, "
    "product briefs, and operating runbooks from the indexed documents. Always cite the "
    "document. If the answer requires live metrics/numbers (yield %, OTD %, backlog units), "
    "say that belongs to the Supply Chain data agent and answer only the policy/contract part.")

def _find_ka(name):
    r = requests.get(f"{host}/api/2.0/agent-bricks/knowledge-assistants", headers=H)
    if r.status_code < 400:
        for k in r.json().get("knowledge_assistants", []):
            if k.get("name", "").replace(" ", "_") == name.replace(" ", "_"):
                return k.get("id") or k.get("tile_id")
    return None

body = {"name": ka_name, "description": "Intel supply-chain policies, supplier contracts, product briefs, runbooks.",
        "instructions": KA_INSTRUCTIONS,
        "knowledge_sources": [{"type": "volume", "volume_path": vol_path}]}
existing = _find_ka(ka_name)
if existing:
    r = requests.patch(f"{host}/api/2.0/agent-bricks/knowledge-assistants/{existing}", headers=H, json=body)
else:
    r = requests.post(f"{host}/api/2.0/agent-bricks/knowledge-assistants", headers=H, json=body)
print(r.status_code, r.text[:1000])
r.raise_for_status()
ka_tile_id = existing or r.json().get("id") or r.json().get("tile_id")
```

> If Step 2's REST path returns 404/400 on FEVM, the surface differs by version — fall back to creating the KA via the workspace UI once, capture its tile_id, and set it as a notebook widget `ka_tile_id`. The polling + exit (Step 3) is unchanged. Record the working call in the notebook.

- [ ] **Step 3: Poll until ONLINE, then exit the contract dict**

```python
# COMMAND ----------
# MAGIC %md ### 3. Wait for the KA endpoint to come ONLINE
ka_endpoint = f"ka-{ka_tile_id}-endpoint"
deadline = 600
for waited in range(0, deadline, 20):
    g = requests.get(f"{host}/api/2.0/agent-bricks/knowledge-assistants/{ka_tile_id}", headers=H)
    status = (g.json() or {}).get("endpoint_status", "UNKNOWN") if g.status_code < 400 else "UNKNOWN"
    print(f"  status={status} (waited {waited}s)")
    if "ONLINE" in str(status): break
    time.sleep(20)
print(f"✓ KA ready: {ka_name} ({ka_tile_id}) endpoint={ka_endpoint}")
dbutils.notebook.exit(json.dumps({"ka_tile_id": ka_tile_id, "ka_endpoint": ka_endpoint, "ka_name": ka_name}))
```

- [ ] **Step 4: Lint the notebook compiles (local syntax check)**

```bash
python -m py_compile intel-workshop/bundles/intel_workshop/src/notebooks/12_create_knowledge_assistant.py && echo OK
```
Expected: `OK` (Databricks `# MAGIC`/`# COMMAND` lines are comments — valid Python).

- [ ] **Step 5: Commit**

```bash
git add intel-workshop/bundles/intel_workshop/src/notebooks/12_create_knowledge_assistant.py
git commit -m "Add notebook 12: synth docs -> Volume -> Knowledge Assistant

Co-authored-by: Isaac"
```

---

## Task 5: Notebook 13 — Multi-Agent Supervisor (routing Genie + KA)

**Files:**
- Create: `intel-workshop/bundles/intel_workshop/src/notebooks/13_supervisor_agent.py`

**Interfaces:**
- Consumes: widgets `catalog`, `schema`, `supervisor_name`, `genie_space_title`, `ka_name`; the Genie space created by shipped `06` (discovered by title) and the KA from notebook 12 (discovered by name).
- Produces: `dbutils.notebook.exit(json.dumps({"supervisor_endpoint": ENDPOINT_NAME, "supervisor_tile_id": ...}))`. Notebook 14 and the app consume `supervisor_endpoint`.

> **SDK-surface note:** RamVegiraju 03 uses `databricks.sdk.service.supervisoragents` (`SupervisorAgent`, `Tool`, `GenieSpace`, `w.supervisor_agents.create_supervisor_agent/create_tool`). The Agent Bricks `manage_mas` tool wraps the same backend with an `agents=[{name, description, ka_tile_id|genie_space_id, ...}]` shape. Prefer the REST surface the tool wraps (single create-or-update call with both sub-agents) for portability; verify on FEVM with the same probe as Task 4 Step "verification".

- [ ] **Step 1: Header, widgets, discover the Genie space id and KA tile id**

```python
# Databricks notebook source
# MAGIC %md
# MAGIC # 13 — Multi-Agent Supervisor: route Genie (data) vs Knowledge Assistant (docs)
# COMMAND ----------
dbutils.widgets.text("catalog", ""); dbutils.widgets.text("schema", "intel_workshop")
dbutils.widgets.text("supervisor_name", "Intel Workshop Supervisor")
dbutils.widgets.text("genie_space_title", "Intel Workshop - Supply Chain")
dbutils.widgets.text("ka_name", "Intel Workshop - Supply Chain Knowledge")
import json, time, requests
catalog = dbutils.widgets.get("catalog"); schema = dbutils.widgets.get("schema")
sup_name = dbutils.widgets.get("supervisor_name")
genie_title = dbutils.widgets.get("genie_space_title"); ka_name = dbutils.widgets.get("ka_name")
ctx = dbutils.notebook.entry_point.getDbutils().notebook().getContext()
host = ctx.apiUrl().get(); token = ctx.apiToken().get()
H = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

# Genie space id: the shipped 06 records it in _genie_config keyed by 'supply_chain'.
rows = spark.sql(f"SELECT space_id FROM `{catalog}`.`{schema}`.`_genie_config` WHERE space_key='supply_chain'").collect()
assert rows, "Supply Chain Genie space not found — run the shipped intel_workshop_genie job (06) first."
GENIE_SPACE_ID = rows[0]["space_id"]

# KA tile id by name (matches notebook 12).
def _find_ka(name):
    r = requests.get(f"{host}/api/2.0/agent-bricks/knowledge-assistants", headers=H)
    for k in (r.json().get("knowledge_assistants", []) if r.status_code < 400 else []):
        if k.get("name","").replace(" ","_") == name.replace(" ","_"):
            return k.get("id") or k.get("tile_id")
    raise RuntimeError(f"KA '{name}' not found — run notebook 12 first.")
KA_TILE_ID = _find_ka(ka_name)
print("Genie space:", GENIE_SPACE_ID, "| KA tile:", KA_TILE_ID)
```

- [ ] **Step 2: Define the tuned descriptions + routing instructions (the core lesson)**

```python
# COMMAND ----------
# MAGIC %md ### Routing tuning — descriptions are the primary lever (per the MAS docs)
GENIE_DESC = (
    "STRUCTURED DATA / SQL metrics for Intel Products supply chain (CCG/DCAI/NEX). Use for any "
    "question asking for NUMBERS or trends: wafer yield % and yield variance, premium-bin mix, "
    "assembly-test capacity utilization, inventory units and days-of-inventory, demand/shipped/"
    "backlog and fill rate, and supplier on-time-delivery RATES. Keywords: how many, which, "
    "highest/lowest, trend, by month, by BU, rate, percent, units.")
KA_DESC = (
    "DOCUMENTS: supply-chain POLICIES, supplier CONTRACTS, product briefs, and operating runbooks. "
    "Use for questions about RULES, THRESHOLDS, PROCEDURES, DEFINITIONS, qualification requirements, "
    "contract terms, and 'what should we do' guidance. Keywords: policy, contract, threshold, "
    "qualify, procedure, runbook, what does the agreement say, how do we handle.")
SUP_INSTRUCTIONS = (
    "You are the Intel Products supply-chain supervisor. Route each question:\n"
    "- Live metrics/numbers/trends -> the Supply Chain DATA (Genie) agent.\n"
    "- Policies, contracts, thresholds, procedures, definitions -> the Knowledge Assistant.\n"
    "- Cross questions (e.g. 'OTD is low, what does policy say?') -> query the DATA agent for the "
    "number AND the Knowledge Assistant for the rule, then synthesize one answer.\n"
    "If a question is ambiguous about whether it wants a number or a rule, ask one clarifying question.")
EXAMPLES = [
    {"question": "Which supplier has the lowest on-time delivery?", "guideline": "Route to the Supply Chain data (Genie) agent."},
    {"question": "What OTD threshold triggers a supplier review?", "guideline": "Route to the Knowledge Assistant (policy doc)."},
    {"question": "Substrate Supplier 1's OTD is low — what should we do?", "guideline": "Cross: get OTD from Genie, policy action from the Knowledge Assistant, then synthesize."},
]
```

- [ ] **Step 3: Create-or-update the supervisor with both sub-agents**

```python
# COMMAND ----------
# MAGIC %md ### Create the supervisor (Agent Bricks)
AGENTS = [
    {"name": "supply_chain_data", "genie_space_id": GENIE_SPACE_ID, "description": GENIE_DESC},
    {"name": "knowledge_assistant", "ka_tile_id": KA_TILE_ID, "description": KA_DESC},
]
body = {"name": sup_name,
        "description": "Routes Intel supply-chain questions between live data (Genie) and documents (Knowledge Assistant).",
        "instructions": SUP_INSTRUCTIONS, "agents": AGENTS, "examples": EXAMPLES}

def _find_mas(name):
    r = requests.get(f"{host}/api/2.0/agent-bricks/supervisor-agents", headers=H)
    for m in (r.json().get("supervisor_agents", []) if r.status_code < 400 else []):
        if m.get("name","").replace(" ","_") == name.replace(" ","_"):
            return m.get("id") or m.get("tile_id")
    return None
existing = _find_mas(sup_name)
if existing:
    r = requests.patch(f"{host}/api/2.0/agent-bricks/supervisor-agents/{existing}", headers=H, json=body)
else:
    r = requests.post(f"{host}/api/2.0/agent-bricks/supervisor-agents", headers=H, json=body)
print(r.status_code, r.text[:1200]); r.raise_for_status()
SUP_TILE_ID = existing or r.json().get("id") or r.json().get("tile_id")
ENDPOINT_NAME = f"mas-{str(SUP_TILE_ID).split('-')[0]}-endpoint"
```

> Same fallback note as Task 4: if the REST path differs on FEVM, capture the working call (or create once in the UI) and set `SUP_TILE_ID`/`ENDPOINT_NAME` accordingly. Keep the descriptions/instructions/examples above verbatim — they are the tuning artifact.

- [ ] **Step 4: Poll ONLINE, smoke-test one question per route, exit**

```python
# COMMAND ----------
# MAGIC %md ### Wait, then smoke-test both routes
from openai import OpenAI
for waited in range(0, 600, 20):
    g = requests.get(f"{host}/api/2.0/serving-endpoints/{ENDPOINT_NAME}", headers=H)
    if g.status_code < 400 and "READY" in str(g.json().get("state", {})): break
    print(f"  provisioning… ({waited}s)"); time.sleep(20)
client = OpenAI(api_key=token, base_url=f"{host}/serving-endpoints")
for q in ["Which supplier has the lowest on-time delivery?",
          "What OTD threshold triggers a supplier review per policy?"]:
    resp = client.responses.create(model=ENDPOINT_NAME, input=[{"role":"user","content":q}])
    tools = [i.name for i in resp.output if getattr(i,"type","")=="function_call"]
    print(f"Q: {q}\n  routed to: {tools}\n")
dbutils.notebook.exit(json.dumps({"supervisor_endpoint": ENDPOINT_NAME, "supervisor_tile_id": SUP_TILE_ID}))
```

- [ ] **Step 5: Syntax check + commit**

```bash
python -m py_compile intel-workshop/bundles/intel_workshop/src/notebooks/13_supervisor_agent.py && echo OK
git add intel-workshop/bundles/intel_workshop/src/notebooks/13_supervisor_agent.py
git commit -m "Add notebook 13: supervisor routing Genie (data) vs KA (docs)

Co-authored-by: Isaac"
```

---

## Task 6: Notebook 14 Part A — trace-first (easy)

**Files:**
- Create: `intel-workshop/bundles/intel_workshop/src/notebooks/14_evaluate_supervisor.py`

**Interfaces:**
- Consumes: widget `supervisor_endpoint` (or auto-discovers the user's `mas-*-endpoint`); `catalog`, `schema`, `fixtures_path`.
- Produces: nothing exported; sets the MLflow experiment used by Part B.

- [ ] **Step 1: Install pins, setup, endpoint discovery**

```python
# Databricks notebook source
# MAGIC %pip install "mlflow[databricks]>=3.12.0" openai databricks-sdk --quiet
# MAGIC %restart_python
# COMMAND ----------
# MAGIC %md
# MAGIC # 14 — Evaluate the Supervisor (Part A: trace-first → Part B: scored)
# MAGIC **Part A teaches eval by *looking at a trace*** before any scorer code.
# COMMAND ----------
dbutils.widgets.text("supervisor_endpoint", "")
dbutils.widgets.text("catalog",""); dbutils.widgets.text("schema","intel_workshop")
dbutils.widgets.text("fixtures_path","")
import os, time, json, mlflow
from openai import OpenAI
from databricks.sdk import WorkspaceClient
w = WorkspaceClient()
user = w.current_user.me().user_name
ENDPOINT = dbutils.widgets.get("supervisor_endpoint") or next(
    e.name for e in w.serving_endpoints.list()
    if e.name.startswith("mas-") and e.name.endswith("-endpoint") and e.creator == user)
mlflow.set_experiment(f"/Users/{user}/intel_supervisor_eval")
ctx = dbutils.notebook.entry_point.getDbutils().notebook().getContext()
host = ctx.apiUrl().get(); token = ctx.apiToken().get()
client = OpenAI(api_key=token, base_url=f"{host}/serving-endpoints")
```

- [ ] **Step 2: Turn on tracing, ask 3 questions (data / policy / cross), print routing**

```python
# COMMAND ----------
# MAGIC %md ## Part A — ask 3 questions, then OPEN THE TRACE in the MLflow UI
mlflow.openai.autolog()  # every call becomes a trace under the experiment above

def ask(q):
    with mlflow.start_span(name="supervisor_q") as s:
        s.set_inputs({"question": q})
        r = client.responses.create(model=ENDPOINT, input=[{"role":"user","content":q}])
        text = "".join(c.text for it in r.output if hasattr(it,"content")
                        for c in it.content if hasattr(c,"text"))
        routed = [it.name for it in r.output if getattr(it,"type","")=="function_call"]
        s.set_outputs({"answer": text, "routed_to": routed})
        return text, routed

for q in ["Which supplier has the lowest on-time delivery?",            # -> data (Genie)
          "What OTD threshold triggers a supplier review per policy?",  # -> docs (KA)
          "Substrate Supplier 1's OTD is low — what does policy say?"]: # -> both
    a, routed = ask(q); print(f"Q: {q}\n  routed_to={routed}\n  A: {a[:200]}…\n")
```

- [ ] **Step 3: Markdown cell — the trace-reading walkthrough + the single-span caveat**

```python
# COMMAND ----------
# MAGIC %md
# MAGIC ### 👀 Now open the trace (Experiments → intel_supervisor_eval → Traces)
# MAGIC For each question, read the trace tree to SEE the routing decision and answer.
# MAGIC
# MAGIC **Important — why routing isn't a separate span:** the supervisor runs its tools
# MAGIC *server-side*, so the trace shows a single `CHAT_MODEL` span with **no `TOOL` spans**.
# MAGIC We read the routed agent from `response.output` `function_call` items (the `routed_to`
# MAGIC field above) — NOT from spans. This is also why MLflow's built-in `ToolCallCorrectness`
# MAGIC scorer does not apply here; Part B uses a custom `routing_correctness` scorer instead.
```

- [ ] **Step 4: Syntax check + commit (Part A only; Part B appended in Task 7)**

```bash
python -m py_compile intel-workshop/bundles/intel_workshop/src/notebooks/14_evaluate_supervisor.py && echo OK
git add intel-workshop/bundles/intel_workshop/src/notebooks/14_evaluate_supervisor.py
git commit -m "Add notebook 14 Part A: trace-first supervisor eval

Co-authored-by: Isaac"
```

---

## Task 7: Notebook 14 Part B — scored eval with v1_baseline vs v2_tuned

**Files:**
- Modify: `intel-workshop/bundles/intel_workshop/src/notebooks/14_evaluate_supervisor.py` (append)

**Interfaces:**
- Consumes: `supply_chain_ground_truth.json` (tagged `genie`) + `knowledge_ground_truth.json`; `ENDPOINT`, `client` from Part A.
- Produces: two MLflow runs (`v1_baseline`, `v2_tuned`) with `routing_correctness`, `Correctness`, and a `make_judge` quality score.

- [ ] **Step 1: Build the combined eval dataset (nested inputs/expectations)**

```python
# COMMAND ----------
# MAGIC %md ## Part B — scored evaluation (best-practice: grounded + named runs)
import json
fx = dbutils.widgets.get("fixtures_path")
def _load(path, default_tool=None):
    out=[]
    for it in json.load(open(path)).get("ground_truth", []):
        tool = it.get("expected_tool", default_tool)
        exp = {"expected_tool": tool, "category": it.get("category","")}
        if it.get("expected_facts"): exp["expected_facts"] = it["expected_facts"]
        out.append({"inputs": {"question": it["question"]}, "expectations": exp})
    return out
# shipped supply-chain questions route to Genie; KA fixture carries its own expected_tool
eval_data = _load(f"{fx}/eval/supply_chain_ground_truth.json", default_tool="genie")[:8] \
          + _load(f"{fx}/eval/knowledge_ground_truth.json")
print(f"{len(eval_data)} eval questions")
```

- [ ] **Step 2: Define scorers — deterministic routing + grounded Correctness + judge**

```python
# COMMAND ----------
from mlflow.genai.scorers import scorer, Correctness
from mlflow.genai.judges import make_judge
from mlflow.entities import Feedback

ROUTE_BY_TOOL = {"genie": "supply_chain_data", "knowledge_assistant": "knowledge_assistant"}

@scorer
def routing_correctness(outputs, expectations):
    routed = set(outputs.get("routed_to", []))
    want = expectations.get("expected_tool")
    if want == "both":
        need = {"supply_chain_data", "knowledge_assistant"}
        ok = need.issubset(routed)
        return Feedback(value="yes" if ok else "no", rationale=f"need both; routed={routed}")
    target = ROUTE_BY_TOOL.get(want, want)
    return Feedback(value="yes" if target in routed else "no",
                    rationale=f"want {target}; routed={routed}")

answer_quality = make_judge(
    name="answer_quality",
    instructions=("Does the response in {{ outputs }} correctly and completely answer "
                  "{{ inputs }} for an Intel supply-chain analyst? Penalize fabricated numbers "
                  "or policy claims not supported by the question's domain."),
    model="databricks:/databricks-claude-sonnet-4")
```

- [ ] **Step 3: predict_fn (unpacked kwarg) + v1_baseline run**

```python
# COMMAND ----------
QUESTION_DELAY = 3  # dodge Genie rate limits
def predict_fn(question):           # NOTE: unpacked kwarg, not a dict
    time.sleep(QUESTION_DELAY)
    r = client.responses.create(model=ENDPOINT, input=[{"role":"user","content":question}])
    text = "".join(c.text for it in r.output if hasattr(it,"content")
                    for c in it.content if hasattr(c,"text"))
    routed = [it.name for it in r.output if getattr(it,"type","")=="function_call"]
    return {"response": text, "routed_to": routed}

with mlflow.start_run(run_name="v1_baseline"):
    res_v1 = mlflow.genai.evaluate(
        data=eval_data, predict_fn=predict_fn,
        scorers=[routing_correctness, Correctness(), answer_quality])
print("v1 metrics:", res_v1.metrics)
```

- [ ] **Step 4: Markdown — tune, then v2_tuned run (the lift)**

```python
# COMMAND ----------
# MAGIC %md ### Tune routing, then re-run as v2_tuned
# MAGIC Apply ONE concrete tuning lever from the MAS docs — sharpen the sub-agent **descriptions**
# MAGIC and add **examples/guidelines** in notebook 13 (descriptions are the primary routing lever;
# MAGIC guidelines "apply right after they are saved"). Re-run notebook 13's create-or-update with
# MAGIC the improved text, then re-run the cell below. Compare `v1_baseline` vs `v2_tuned` in the
# MAGIC MLflow **Evaluation** UI to see the routing/quality lift.
# COMMAND ----------
with mlflow.start_run(run_name="v2_tuned"):
    res_v2 = mlflow.genai.evaluate(
        data=eval_data, predict_fn=predict_fn,
        scorers=[routing_correctness, Correctness(), answer_quality])
print("v2 metrics:", res_v2.metrics)
```

- [ ] **Step 5: Syntax check + commit**

```bash
python -m py_compile intel-workshop/bundles/intel_workshop/src/notebooks/14_evaluate_supervisor.py && echo OK
git add intel-workshop/bundles/intel_workshop/src/notebooks/14_evaluate_supervisor.py
git commit -m "Add notebook 14 Part B: scored eval, v1_baseline vs v2_tuned

Co-authored-by: Isaac"
```

---

## Task 8: Add the supervisor job to the bundle

**Files:**
- Modify: `intel-workshop/bundles/intel_workshop/resources/jobs.yml` (append a new job)
- Modify: `intel-workshop/bundles/intel_workshop/databricks.yml` (add `supervisor_name`, `ka_name` vars — defaults allowed since they're names, not workspace ids)

**Interfaces:**
- Consumes: existing bundle vars `catalog`, `schema`, `warehouse_id`; new `supervisor_name`, `ka_name`.

- [ ] **Step 1: Add name vars to `databricks.yml` `variables:` (do not touch existing ones)**

```yaml
  ka_name:
    description: "Knowledge Assistant name"
    default: Intel Workshop - Supply Chain Knowledge
  supervisor_name:
    description: "Supervisor agent name"
    default: Intel Workshop Supervisor
```

- [ ] **Step 2: Append the job to `resources/jobs.yml`** (mirrors the shipped serverless task style; fixtures_path uses `${workspace.file_path}/fixtures`)

```yaml
    intel_workshop_supervisor:
      name: intel_workshop_supervisor
      max_concurrent_runs: 1
      tasks:
        - task_key: knowledge_assistant
          notebook_task:
            notebook_path: ../src/notebooks/12_create_knowledge_assistant.py
            base_parameters:
              catalog: ${var.catalog}
              schema: ${var.schema}
              ka_name: ${var.ka_name}
              docs_volume: ka_docs
              fixtures_path: ${workspace.file_path}/fixtures
          environment_key: serverless
        - task_key: supervisor
          depends_on: [{ task_key: knowledge_assistant }]
          notebook_task:
            notebook_path: ../src/notebooks/13_supervisor_agent.py
            base_parameters:
              catalog: ${var.catalog}
              schema: ${var.schema}
              supervisor_name: ${var.supervisor_name}
              genie_space_title: ${var.space_title_supply_chain}
              ka_name: ${var.ka_name}
          environment_key: serverless
        - task_key: evaluate
          depends_on: [{ task_key: supervisor }]
          notebook_task:
            notebook_path: ../src/notebooks/14_evaluate_supervisor.py
            base_parameters:
              catalog: ${var.catalog}
              schema: ${var.schema}
              fixtures_path: ${workspace.file_path}/fixtures
          environment_key: serverless
      environments:
        - environment_key: serverless
          spec:
            client: "2"
```

- [ ] **Step 3: Validate the bundle parses**

```bash
cd intel-workshop/bundles/intel_workshop
databricks bundle validate --var catalog=PLACEHOLDER --var schema=intel_workshop \
  --var warehouse_id=PLACEHOLDER --var run_user=chandhana.padmanabhan@databricks.com
```
Expected: "Validation OK!" and `intel_workshop_supervisor` listed in resources.

- [ ] **Step 4: Commit**

```bash
git add intel-workshop/bundles/intel_workshop/resources/jobs.yml intel-workshop/bundles/intel_workshop/databricks.yml
git commit -m "Add intel_workshop_supervisor job (12 -> 13 -> 14)

Co-authored-by: Isaac"
```

---

## Task 9: Streamlit chat app on the supervisor endpoint

**Files:**
- Create: `intel-workshop/app/app.py`, `intel-workshop/app/app.yaml`, `intel-workshop/app/requirements.txt`
- Create: `intel-workshop/bundles/intel_workshop/resources/app.yml`

**Interfaces:**
- Consumes: a serving-endpoint resource (the `mas-*-endpoint`) injected as env `SERVING_ENDPOINT`.

- [ ] **Step 1: `app/requirements.txt`**

```text
streamlit
openai
databricks-sdk
```

- [ ] **Step 2: `app/app.yaml`** (binds the supervisor endpoint as a resource; app SP needs CAN_QUERY)

```yaml
command: ["streamlit", "run", "app.py"]
env:
  - name: SERVING_ENDPOINT
    valueFrom: serving-endpoint
```

- [ ] **Step 3: `app/app.py`** — minimal chat that shows the routed agent

```python
import os, streamlit as st
from databricks.sdk import WorkspaceClient
from openai import OpenAI

st.set_page_config(page_title="Intel Supply-Chain Supervisor", page_icon="🔷")
st.title("Intel Supply-Chain Supervisor")
endpoint = os.environ["SERVING_ENDPOINT"]
w = WorkspaceClient()
client = OpenAI(api_key=w.config.token, base_url=f"{w.config.host}/serving-endpoints")

if "msgs" not in st.session_state: st.session_state.msgs = []
for m in st.session_state.msgs:
    st.chat_message(m["role"]).markdown(m["content"])

if q := st.chat_input("Ask about supply-chain data or policy…"):
    st.session_state.msgs.append({"role": "user", "content": q})
    st.chat_message("user").markdown(q)
    r = client.responses.create(model=endpoint, input=[{"role": "user", "content": q}])
    text = "".join(c.text for it in r.output if hasattr(it, "content")
                    for c in it.content if hasattr(c, "text"))
    routed = [it.name for it in r.output if getattr(it, "type", "") == "function_call"]
    if routed: text += f"\n\n_routed to: {', '.join(routed)}_"
    st.session_state.msgs.append({"role": "assistant", "content": text})
    st.chat_message("assistant").markdown(text)
```

- [ ] **Step 4: `resources/app.yml`** (the endpoint name is set at deploy time — Task 11 wires the real `mas-*-endpoint`)

```yaml
resources:
  apps:
    supervisor_chat:
      name: intel-supervisor-chat
      description: "Chat UI for the Intel supply-chain supervisor"
      source_code_path: ../../app
      resources:
        - name: serving-endpoint
          serving_endpoint:
            name: ${var.supervisor_endpoint_name}
            permission: CAN_QUERY
```

- [ ] **Step 5: Add `supervisor_endpoint_name` var to `databricks.yml`** (empty default; set at deploy)

```yaml
  supervisor_endpoint_name:
    description: "mas-*-endpoint backing the chat app (set after notebook 13 prints it)"
    default: ""
```

- [ ] **Step 6: Validate + commit**

```bash
cd intel-workshop/bundles/intel_workshop
databricks bundle validate --var catalog=PLACEHOLDER --var schema=intel_workshop \
  --var warehouse_id=PLACEHOLDER --var run_user=chandhana.padmanabhan@databricks.com \
  --var supervisor_endpoint_name=placeholder-endpoint
cd /Users/chandhana.padmanabhan/claude-project/intel
git add intel-workshop/app intel-workshop/bundles/intel_workshop/resources/app.yml intel-workshop/bundles/intel_workshop/databricks.yml
git commit -m "Add Streamlit supervisor chat app + app resource

Co-authored-by: Isaac"
```

---

## Task 10: WORKSHOP_FLOW.md — the 2-hour runbook

**Files:**
- Create: `intel-workshop/WORKSHOP_FLOW.md`

- [ ] **Step 1: Write the runbook** with this structure (prose + the exact commands):
  - **0:00–0:20 Deploy the base** — `DEPLOY.sh`/manual bundle deploy + `intel_workshop_build` + `intel_workshop_genie`; verify the Schema Map dashboard and ask the Supply Chain space the yield-variance question (expect Core Ultra 9 285).
  - **0:20–0:45 Build the Knowledge Assistant (nb 12)** — what the docs are, run 12, watch it index/come ONLINE; ask the KA a policy question in the UI.
  - **0:45–1:10 Build the Supervisor (nb 13)** — the routing concept (Genie=numbers, KA=docs); descriptions are the lever; run 13; watch both smoke-test routes; note the printed `mas-*-endpoint`.
  - **1:10–1:40 Evaluate (nb 14)** — Part A: ask 3 Qs, open the trace, read routing, explain the single-span caveat; Part B: run v1_baseline, sharpen descriptions in 13, run v2_tuned, compare in the Evaluation UI.
  - **1:40–2:00 Deploy the app + wrap** — set `supervisor_endpoint_name`, `databricks bundle deploy`, open the app, ask a data and a policy question; recap; "next steps" = MemAlign judge alignment + production monitoring.
  - A **facilitator cheat-sheet** table: each artifact, the command, and the expected "aha".

- [ ] **Step 2: Commit**

```bash
git add intel-workshop/WORKSHOP_FLOW.md
git commit -m "Add 2-hour workshop runbook

Co-authored-by: Isaac"
```

---

## Task 11: Deploy and validate end-to-end on e2-demo-west

**Target:** workspace e2-demo-west (`o=2556758628403379`), profile `e2-demo-west` (already authenticated). Confirm a serverless SQL warehouse id (`CAN_USE`): `databricks --profile e2-demo-west warehouses list` (reference id `75fd8278393d07eb`). Pick a writable catalog: `databricks --profile e2-demo-west catalogs list`.

- [ ] **Step 1: Probe the Agent Bricks SDK/REST surface (resolve Task 4/5 fallbacks)**

Run a tiny notebook/job or `databricks --profile e2-demo-west api get /api/2.0/agent-bricks/knowledge-assistants` to confirm the KA/MAS REST paths and field names on this workspace. If they differ from the plan's assumed `/api/2.0/agent-bricks/...`, fix notebooks 12/13 to the confirmed surface and re-commit before deploying.

- [ ] **Step 2: Deploy the base + build + genie**

```bash
cd intel-workshop/bundles/intel_workshop
VARS="--var catalog=<CATALOG> --var schema=intel_workshop --var warehouse_id=<WID> --var run_user=chandhana.padmanabhan@databricks.com"
databricks bundle deploy --target dev --profile e2-demo-west $VARS
databricks bundle run intel_workshop_build --target dev --profile e2-demo-west $VARS
databricks bundle run intel_workshop_genie --target dev --profile e2-demo-west $VARS
```
Expected: build job all tasks SUCCESS; genie job creates the Supply Chain space.

- [ ] **Step 3: Run the supervisor job (12 → 13 → 14)**

```bash
databricks bundle run intel_workshop_supervisor --target dev --profile e2-demo-west $VARS
```
Expected: `knowledge_assistant` SUCCESS (KA ONLINE), `supervisor` SUCCESS (prints `mas-*-endpoint`; both smoke-test routes resolve correctly), `evaluate` SUCCESS (two runs logged).

- [ ] **Step 4: Verify the eval lift in MLflow**

Open Experiments → `intel_supervisor_eval` → Evaluation. Confirm `v1_baseline` and `v2_tuned` both present and `routing_correctness`/`answer_quality` are populated. Capture the numbers for the runbook.

- [ ] **Step 5: Deploy the app with the real endpoint**

```bash
SUP_EP=$(databricks --profile e2-demo-west serving-endpoints list | grep -oE 'mas-[a-z0-9]+-endpoint' | head -1)
databricks bundle deploy --target dev --profile e2-demo-west $VARS --var supervisor_endpoint_name=$SUP_EP
databricks bundle run supervisor_chat --target dev --profile e2-demo-west $VARS --var supervisor_endpoint_name=$SUP_EP 2>/dev/null || true
```
Then open the app URL (`databricks --profile e2-demo-west apps list`), ask one data question and one policy question, confirm correct routing in the UI.

- [ ] **Step 6: Final commit (any surface fixes from Step 1) + record results**

```bash
cd /Users/chandhana.padmanabhan/claude-project/intel
git add -A
git commit -m "FEVM validation: surface fixes + recorded eval lift

Co-authored-by: Isaac"
```

---

## Self-Review

**Spec coverage:**
- Clone base bundle → Task 1. ✅
- KA + synth docs → Tasks 2, 4. ✅
- KA ground truth → Task 3. ✅
- Supervisor routing (tuned descriptions/instructions/examples) → Task 5. ✅
- Progressive eval Part A (trace-first) → Task 6; Part B (scored, v1/v2, grounded Correctness, custom routing scorer, judge, versioned dataset option) → Task 7. ✅
- MLflow best-practice fixes (grounded Correctness, named runs, single-span caveat, correct API mechanics) → Tasks 6–7 + Global Constraints. ✅
- Job 12→13→14 → Task 8. ✅
- Streamlit app + app resource → Task 9. ✅
- Runbook → Task 10. ✅
- Live FEVM deploy + E2E validation → Task 11. ✅

**Open risk carried into execution (not a placeholder — a verification step):** the exact Agent Bricks KA/MAS REST/SDK surface is workspace/version-dependent; Task 11 Step 1 resolves it before deploy, and Tasks 4/5 carry explicit fallbacks. This is the single thing most likely to need adjustment at build time.

**Type consistency:** routing labels are consistent — sub-agent names `supply_chain_data` / `knowledge_assistant` are used identically in Task 5 (creation), Task 6/7 (`routed_to` parsing + `ROUTE_BY_TOOL`), and the ground-truth `expected_tool` values (`genie`→`supply_chain_data`, `knowledge_assistant`, `both`). `supervisor_endpoint` is the contract key from nb13 consumed by nb14/app.
