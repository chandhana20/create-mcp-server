# Databricks notebook source
# MAGIC %md
# MAGIC # Step 1 — Create the Intel Corp Planning Genie space programmatically
# MAGIC
# MAGIC We do this with the **Databricks SDK + Genie REST API**, not the UI:
# MAGIC - Genie space config sits in this notebook → checked into git → reproducible
# MAGIC - Same `space_id` reused across dev/test/prod
# MAGIC - We can re-run after every curation change and re-score the benchmark
# MAGIC
# MAGIC At the end of this notebook we run the 3 **anchor benchmark questions** against the bare space (no metric views, no sample queries, no instructions).
# MAGIC The accuracy here is the **baseline** — every subsequent step in this hour should beat it.

# COMMAND ----------

# MAGIC %pip install -q databricks-sdk mlflow
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

CATALOG = "workshop"
SCHEMA  = "corp_planning"
GENIE_SPACE_NAME = "intel-corp-planning"

# Pick a warehouse — auto-detect the smallest running serverless one.
from databricks.sdk import WorkspaceClient
w = WorkspaceClient()

warehouses = sorted(
    [wh for wh in w.warehouses.list() if wh.state and wh.state.value in ("RUNNING", "STOPPED")],
    key=lambda wh: (wh.state.value != "RUNNING", wh.cluster_size or "X-Large"),
)
WAREHOUSE_ID = warehouses[0].id
print(f"Using warehouse: {warehouses[0].name} ({WAREHOUSE_ID})")

# COMMAND ----------

# MAGIC %md ## 1.1 Create or update the space
# MAGIC We use the Genie REST API directly (`/api/2.0/genie/spaces`).
# MAGIC The SDK has `w.genie` for conversations, but space CRUD is REST-only today.

# COMMAND ----------

import json, time, requests
from databricks.sdk.core import Config

cfg = Config()
HOST  = cfg.host.rstrip("/")
TOKEN = cfg.token if hasattr(cfg, "token") and cfg.token else cfg.authenticate().get("Authorization", "").replace("Bearer ", "")
HEADERS = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}

TABLES = [
    f"{CATALOG}.{SCHEMA}.dim_business_unit",
    f"{CATALOG}.{SCHEMA}.dim_product",
    f"{CATALOG}.{SCHEMA}.dim_customer",
    f"{CATALOG}.{SCHEMA}.dim_fab",
    f"{CATALOG}.{SCHEMA}.dim_quarter",
    f"{CATALOG}.{SCHEMA}.fact_demand_forecast",
    f"{CATALOG}.{SCHEMA}.fact_orders",
    f"{CATALOG}.{SCHEMA}.fact_supply_plan",
    f"{CATALOG}.{SCHEMA}.fact_yield",
    f"{CATALOG}.{SCHEMA}.fact_capacity",
]

DESCRIPTION = """Intel corporate planning Genie space — supply, demand, yield/binning, and capacity loading by BU.

Tables:
- dim_business_unit, dim_product, dim_customer, dim_fab, dim_quarter
- fact_demand_forecast (rolling forecast: forecast_quarter -> target_quarter)
- fact_orders (committed demand; ordered_units - fulfilled_units = unfulfilled demand)
- fact_supply_plan (planned wafer starts / die / units by fab)
- fact_yield (per-lot yield + bin distribution, with the forecast values for that lot)
- fact_capacity (capacity_wafer_starts vs loaded_wafer_starts by BU/fab/quarter)

Common joins:
  fact_orders -> dim_customer (customer_id), dim_product (product_id)
  fact_yield  -> dim_product (product_id), dim_fab (fab_id)
  fact_capacity -> dim_business_unit (bu_code), dim_fab (fab_id)
"""

ANCHOR_SAMPLE_QUESTIONS = [
    "Which product families are experiencing the largest yield variance from forecast in the last 4 quarters?",
    "Which customer segments and product families have the highest unfulfilled demand?",
    "What is the demand trend by BU for the next 4 quarters, and how does that compare to capacity loading?",
]

def find_space_by_name(name: str):
    r = requests.get(f"{HOST}/api/2.0/genie/spaces", headers=HEADERS,
                     params={"page_size": 100})
    r.raise_for_status()
    for s in r.json().get("spaces", []):
        if s.get("title") == name:
            return s["space_id"]
    return None

space_id = find_space_by_name(GENIE_SPACE_NAME)
payload = {
    "title": GENIE_SPACE_NAME,
    "description": DESCRIPTION,
    "warehouse_id": WAREHOUSE_ID,
    "table_identifiers": TABLES,
    "sample_questions": ANCHOR_SAMPLE_QUESTIONS,
}

if space_id:
    print(f"Updating existing space {space_id}")
    r = requests.patch(f"{HOST}/api/2.0/genie/spaces/{space_id}",
                       headers=HEADERS, data=json.dumps(payload))
else:
    print("Creating new space")
    r = requests.post(f"{HOST}/api/2.0/genie/spaces",
                      headers=HEADERS, data=json.dumps(payload))
r.raise_for_status()
space_id = r.json().get("space_id", space_id)
print(f"Genie space ready: {space_id}")
print(f"URL: {HOST}/genie/spaces/{space_id}")

dbutils.jobs.taskValues.set("genie_space_id", space_id)

# COMMAND ----------

# MAGIC %md ## 1.2 Run the 3 anchor questions via Conversation API (baseline run)

# COMMAND ----------

def ask_genie(space_id: str, question: str, timeout_s: int = 60):
    """Start a conversation, poll, return the SQL + tabular answer."""
    r = requests.post(
        f"{HOST}/api/2.0/genie/spaces/{space_id}/start-conversation",
        headers=HEADERS,
        data=json.dumps({"content": question}),
    )
    r.raise_for_status()
    body = r.json()
    conv_id = body["conversation_id"]
    msg_id  = body["message_id"]

    deadline = time.time() + timeout_s
    while time.time() < deadline:
        msg = requests.get(
            f"{HOST}/api/2.0/genie/spaces/{space_id}/conversations/{conv_id}/messages/{msg_id}",
            headers=HEADERS,
        ).json()
        status = msg.get("status")
        if status in ("COMPLETED", "FAILED"):
            break
        time.sleep(2)

    sql = None
    rows = []
    for att in msg.get("attachments", []):
        if "query" in att:
            sql = att["query"].get("query")
            attachment_id = att.get("attachment_id")
            if attachment_id:
                qr = requests.get(
                    f"{HOST}/api/2.0/genie/spaces/{space_id}/conversations/"
                    f"{conv_id}/messages/{msg_id}/query-result/{attachment_id}",
                    headers=HEADERS,
                ).json()
                rows = (qr.get("statement_response", {})
                          .get("result", {})
                          .get("data_typed_array", []))[:10]
    return {"status": status, "sql": sql, "rows": rows, "raw": msg}

baseline = []
for q in ANCHOR_SAMPLE_QUESTIONS:
    print(f"\n>>> {q}")
    out = ask_genie(space_id, q)
    print(f"status: {out['status']}")
    print(f"sql:\n{out['sql']}")
    baseline.append({"question": q, **out})

# COMMAND ----------

# MAGIC %md
# MAGIC ### What to look for in the baseline run
# MAGIC
# MAGIC Things Genie will probably get wrong without curation:
# MAGIC - **Yield variance** — uses `yield_pct` directly instead of `yield_pct - forecast_yield_pct`
# MAGIC - **Unfulfilled demand** — sums `ordered_units` instead of `ordered_units - fulfilled_units`
# MAGIC - **"Next 4 quarters"** — joins to `dim_quarter` but doesn't use `is_future=true` correctly
# MAGIC - Joins missing or hallucinated; column names guessed
# MAGIC
# MAGIC These are the gaps we close in steps 2–4. Each has a measurable accuracy impact.
