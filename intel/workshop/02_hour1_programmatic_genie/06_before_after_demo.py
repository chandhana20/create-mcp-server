# Databricks notebook source
# MAGIC %md
# MAGIC # Step 6 — The "before/after" demo: raw-data Genie vs trusted-asset Genie
# MAGIC
# MAGIC The goal of this notebook is to **show** Intel — and especially the **business
# MAGIC user audience** in the room — the difference between:
# MAGIC
# MAGIC | Mode | What the Genie space has |
# MAGIC |---|---|
# MAGIC | **Before** (`intel-corp-planning-raw`) | Just the 9 raw fact/dim tables, default Genie behavior. No metric views, no verified queries, no instructions, minimal table comments. |
# MAGIC | **After** (`intel-corp-planning`) | Same data, **plus** UC metric views + verified parametric queries + instructions + cleaned-up table comments. |
# MAGIC
# MAGIC We run the same questions against both, side by side, and show:
# MAGIC 1. Accuracy difference (the benchmark scores)
# MAGIC 2. Trust/UX difference (does the answer cite a verified query?)
# MAGIC 3. **What happens when a business user asks a *new, complex* question** —
# MAGIC    the routing decision: "is this already a trusted query? Or does Genie
# MAGIC    have to author SQL fresh?"
# MAGIC
# MAGIC End of the notebook prints a one-page "share with my team" link.

# COMMAND ----------

# MAGIC %pip install -q databricks-sdk requests
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

import json, time, requests, re
from databricks.sdk.core import Config

cfg = Config()
HOST  = cfg.host.rstrip("/")
TOKEN = cfg.token
HEADERS = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}

CATALOG = "workshop"
SCHEMA  = "corp_planning"

RAW_NAME    = "intel-corp-planning-raw"      # before: pristine, just tables
GOOD_NAME   = "intel-corp-planning"           # after: full curation
TABLES = [f"{CATALOG}.{SCHEMA}." + t for t in [
    "dim_business_unit","dim_product","dim_customer","dim_fab","dim_quarter",
    "fact_demand_forecast","fact_orders","fact_supply_plan","fact_yield","fact_capacity",
]]

def find_space(name):
    r = requests.get(f"{HOST}/api/2.0/genie/spaces", headers=HEADERS,
                     params={"page_size":100}).json()
    for s in r.get("spaces", []):
        if s.get("title") == name: return s["space_id"]
    return None

# COMMAND ----------

# MAGIC %md ## 6.1 Build the "raw" baseline space (no semantic layer at all)

# COMMAND ----------

warehouses = sorted(
    [w for w in requests.get(f"{HOST}/api/2.0/sql/warehouses", headers=HEADERS).json().get("warehouses", [])
     if w.get("state") in ("RUNNING", "STOPPED")],
    key=lambda w: (w.get("state") != "RUNNING", w.get("cluster_size") or "X-Large"))
WAREHOUSE_ID = warehouses[0]["id"]

raw_payload = {
    "title": RAW_NAME,
    "description": "Intel corp planning - RAW. No metric views, no verified queries, no curated instructions. Use for baseline comparison only.",
    "warehouse_id": WAREHOUSE_ID,
    "table_identifiers": TABLES,
    "sample_questions": [],   # deliberately empty
}
raw_id = find_space(RAW_NAME)
if raw_id:
    requests.patch(f"{HOST}/api/2.0/genie/spaces/{raw_id}", headers=HEADERS,
                   data=json.dumps(raw_payload)).raise_for_status()
else:
    raw_id = requests.post(f"{HOST}/api/2.0/genie/spaces", headers=HEADERS,
                           data=json.dumps(raw_payload)).json()["space_id"]
print(f"RAW space:  {HOST}/genie/spaces/{raw_id}")

good_id = find_space(GOOD_NAME)
print(f"GOOD space: {HOST}/genie/spaces/{good_id}")

# COMMAND ----------

# MAGIC %md ## 6.2 The 6 demo questions — easy → hard
# MAGIC The last one is what a business user asks **on the fly** that hasn't been pre-curated.

# COMMAND ----------

DEMO_QUESTIONS = [
    # easy-medium business questions
    "What is total revenue from fulfilled orders in 2025?",
    "Which customer segment has the highest unfulfilled demand?",
    "Which product family has the most negative yield variance vs forecast?",
    "Show capacity utilization by BU for the next 4 quarters.",
    # business-user complex question — multi-hop, novel
    ("If DCAI demand grows 20% next quarter, which fabs hit oversubscription, "
     "and which Hyperscaler customers will be hit by shortfall first?"),
    # ambiguous question (clarification test)
    "How are we doing this quarter?",
]

# COMMAND ----------

def ask(space_id, q, timeout_s=60):
    r = requests.post(f"{HOST}/api/2.0/genie/spaces/{space_id}/start-conversation",
                      headers=HEADERS, data=json.dumps({"content": q}))
    r.raise_for_status()
    body = r.json()
    cid, mid = body["conversation_id"], body["message_id"]
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        msg = requests.get(f"{HOST}/api/2.0/genie/spaces/{space_id}/conversations/"
                           f"{cid}/messages/{mid}", headers=HEADERS).json()
        if msg.get("status") in ("COMPLETED","FAILED"): break
        time.sleep(2)
    sql = None; rows = []; verified = False; clarification = None
    for att in msg.get("attachments", []):
        if "query" in att:
            sql = att["query"].get("query")
            verified = bool(att["query"].get("query_id"))
        if "text" in att:
            clarification = att["text"].get("content")
        aid = att.get("attachment_id")
        if aid and "query" in att:
            qr = requests.get(f"{HOST}/api/2.0/genie/spaces/{space_id}/conversations/"
                              f"{cid}/messages/{mid}/query-result/{aid}",
                              headers=HEADERS).json()
            data = (qr.get("statement_response", {}).get("result", {})
                      .get("data_array", []) or [])
            cols = [c["name"] for c in qr.get("statement_response", {})
                                .get("manifest", {}).get("schema", {})
                                .get("columns", [])]
            rows = [dict(zip(cols, r_)) for r_ in data][:5]
    return {"status": msg.get("status"), "sql": sql, "rows": rows,
            "verified_query": verified, "clarification": clarification}

# COMMAND ----------

# MAGIC %md ## 6.3 Run side-by-side

# COMMAND ----------

print(f"\n{'Q':<3} {'RAW':<10} {'GOOD':<10} {'GOOD used verified?':<22}  Question")
print("-"*120)
results = []
for i, q in enumerate(DEMO_QUESTIONS):
    r_raw  = ask(raw_id,  q)
    r_good = ask(good_id, q)
    results.append({"q": q, "raw": r_raw, "good": r_good})
    print(f"{i+1:<3} {r_raw['status']:<10} {r_good['status']:<10} "
          f"{'YES' if r_good['verified_query'] else 'no':<22}  {q[:80]}")

# COMMAND ----------

# MAGIC %md ## 6.4 Question routing: cached/verified vs Genie-authored
# MAGIC
# MAGIC For each question, decide which "lane" it should flow through in production.
# MAGIC This is the answer to "should this be in the cache layer or should Genie answer it?":
# MAGIC
# MAGIC | Lane | When | Latency | Trust |
# MAGIC |---|---|---|---|
# MAGIC | **Verified Query** (cached SQL with params) | Question matches a pre-built template | <1s warehouse + sub-second match | Highest — SQL has been reviewed |
# MAGIC | **Metric View** (Genie composes MEASURE() calls) | Question is novel but uses canonical metrics/dimensions | 1-3s warehouse | High — metrics are governed |
# MAGIC | **Genie-authored SQL** | Truly novel question | 3-8s warehouse + LLM | Medium — needs review |
# MAGIC | **Escalate to analyst** | Genie returns nothing or low confidence | minutes-hours | Highest, manual |
# MAGIC
# MAGIC The router below shows the heuristic — Intel can wire this into their UI / agent.

# COMMAND ----------

import re

def classify_question(question, genie_response):
    """Return ('verified', 'metric_view', 'authored', 'escalate') + reason."""
    if genie_response.get("clarification") and not genie_response.get("sql"):
        return ("escalate", "Genie asked for clarification — needs analyst input or follow-up turn.")
    sql = genie_response.get("sql") or ""
    if not sql:
        return ("escalate", "No SQL produced.")
    if genie_response.get("verified_query"):
        return ("verified", "Matched a verified parametric query.")
    if re.search(r"\bmv_(orders|yield|demand|capacity)\b", sql, re.I):
        return ("metric_view", "Used a UC metric view as the source.")
    return ("authored", "Genie authored fresh SQL against base tables.")

print(f"\n{'#':<3} {'Lane':<14} Reason / Question")
print("-"*120)
for i, r in enumerate(results):
    lane, reason = classify_question(r["q"], r["good"])
    print(f"{i+1:<3} {lane:<14} {reason}\n     Q: {r['q']}\n")

# COMMAND ----------

# MAGIC %md ## 6.5 What does a business user actually see / do?
# MAGIC
# MAGIC When the workshop attendees go back to their desks:
# MAGIC
# MAGIC 1. **Open the Genie space link** (no SQL knowledge required — natural language)
# MAGIC 2. **Ask their question** — Genie shows the SQL it ran and the result
# MAGIC 3. If the answer is right, click **thumbs up** → it's logged in the Monitoring tab
# MAGIC 4. If it's almost right, **edit the SQL or the prompt** → save as a new verified query
# MAGIC 5. **Share** the space with a UC group (`GRANT USAGE`) or send the URL — same ACL model as a UC table
# MAGIC
# MAGIC Below: print the URLs we'll share + a short user-facing one-pager.

# COMMAND ----------

share_md = f"""
# Intel Corp Planning Genie — try it yourself

**Trusted space:** {HOST}/genie/spaces/{good_id}
*(use this one for anything you'll act on — has metric views, verified queries, and reviewed instructions)*

**Raw / experimental space:** {HOST}/genie/spaces/{raw_id}
*(no semantic layer — useful only to feel the difference)*

## How to ask a great question
- Mention the **business unit** if you care about one (CCG, DCAI, NEX, FOUNDRY, MOBILEYE)
- Specify **which quarters** (or just say "next 4 quarters")
- Use the metric names you'd use in a meeting: revenue, yield variance, unfulfilled demand, utilization

## When the answer is wrong
1. Click **thumbs down** with a one-line reason
2. Tag a Genie owner — that's how we route it
3. If the SQL is close, edit it and **save as a verified query** so the next person gets it right

## Sharing
Share the space URL with a teammate, or grant the underlying group `CAN USE` access.
Genie inherits all UC permissions on the underlying tables — they only see what they're allowed to see.
"""
print(share_md)
dbutils.notebook.exit(share_md)
