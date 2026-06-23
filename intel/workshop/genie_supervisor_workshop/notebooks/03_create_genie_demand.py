# Databricks notebook source
# MAGIC %md
# MAGIC # 03 — Create the Demand Genie space (programmatically)
# MAGIC
# MAGIC Mirrors notebook 02 — same pattern, different domain. The two spaces are kept independent so each is tuned for its audience and the **Supervisor agent in notebook 06 routes between them**.
# MAGIC
# MAGIC **Output:** `demand_space_id` for downstream notebooks.

# COMMAND ----------

# MAGIC %pip install --quiet databricks-sdk==0.41.0
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

dbutils.widgets.text("catalog", "main")
dbutils.widgets.text("schema", "intel_corp_planning_chp")
dbutils.widgets.text("warehouse_id", "")
dbutils.widgets.text("space_name", "Corp Planning - Demand")

CATALOG = dbutils.widgets.get("catalog")
SCHEMA = dbutils.widgets.get("schema")
SCHEMA_FQ = f"{CATALOG}.{SCHEMA}"
SPACE_NAME = dbutils.widgets.get("space_name")
WAREHOUSE_ID = (
    dbutils.widgets.get("warehouse_id")
    or dbutils.jobs.taskValues.get(taskKey="setup", key="warehouse_id", default=None)
)
if not WAREHOUSE_ID:
    raise ValueError("warehouse_id is required (set widget or run notebook 00 first).")

# COMMAND ----------

DESCRIPTION = f"""Genie space for corporate-planning **demand**: rolling demand forecast, customer orders, fulfillment, and revenue. Audience: commercial planners, sales ops, BU finance.

CONVENTIONS:
- Quarter values are stored as strings like '2025Q3'. Filter year with LIKE '2025%'.
- forecast_quarter = when the forecast was made; target_quarter = delivery quarter. Use target_quarter for "demand for X period".
- Unfulfilled demand = ordered_units - fulfilled_units. Fulfillment rate = SUM(fulfilled) / SUM(ordered) (NEVER AVG of per-row rates).
- order_status of 'partial' indicates we shipped some but not all of the ordered units.
- Customer segments: Hyperscaler, OEM, Auto OEM, Channel, Government. Regions: NA, EMEA, APAC, China.
- Forecast confidence < 0.7 = soft forecast.
- BU codes: see dim_business_unit. Common ones in this dataset: CCG, DCAI, NEX, FOUNDRY, MOBILEYE.

PREFERRED OBJECT:
- mv_demand_fulfillment — orders/forecast metric view. Use MEASURE(`Unfulfilled Units`), MEASURE(`Fulfillment Rate Pct`), MEASURE(`Total Revenue Usd`).

For yield, capacity or fab questions, route to the Supply space."""

TABLE_IDENTIFIERS = [
    f"{SCHEMA_FQ}.fact_demand_forecast",
    f"{SCHEMA_FQ}.fact_orders",
    f"{SCHEMA_FQ}.dim_customer",
    f"{SCHEMA_FQ}.dim_product",
    f"{SCHEMA_FQ}.dim_business_unit",
    f"{SCHEMA_FQ}.dim_quarter",
    f"{SCHEMA_FQ}.mv_demand_fulfillment",
]

SAMPLE_QUESTIONS = [
    "Which customer segments and product families have the highest unfulfilled demand?",
    "Top 5 customers by total revenue in 2024.",
    "What is the demand fulfillment rate by customer segment?",
    "Forecast revenue by region for 2026.",
    "Forecast vs actual orders by BU for 2025.",
]

# COMMAND ----------

from databricks.sdk import WorkspaceClient

w = WorkspaceClient()

def find_space_by_name(name: str):
    """SDK first, raw REST fallback for older workspace runtimes."""
    try:
        list_fn = getattr(w.genie, "list_spaces", None)
        if list_fn is not None:
            page_token = None
            while True:
                resp = list_fn(page_token=page_token, page_size=200)
                for s in (resp.spaces or []):
                    if (s.title or "") == name:
                        return {"space_id": s.space_id, "display_name": s.title}
                page_token = getattr(resp, "next_page_token", None)
                if not page_token:
                    return None
    except Exception:
        pass
    page_token = None
    while True:
        query = {"page_size": "200"}
        if page_token:
            query["page_token"] = page_token
        resp = w.api_client.do("GET", "/api/2.0/genie/spaces", query=query)
        for s in resp.get("spaces", []) or []:
            title = s.get("title") or s.get("display_name") or ""
            if title == name:
                return {"space_id": s.get("space_id"), "display_name": title}
        page_token = resp.get("next_page_token")
        if not page_token:
            return None

# COMMAND ----------

space = find_space_by_name(SPACE_NAME)
if space is None:
    raise RuntimeError(
        f"Genie space '{SPACE_NAME}' does not exist yet.\n\n"
        "Bootstrap with the manage_genie MCP tool (from Claude Code):\n\n"
        "    manage_genie(\n"
        f"        action='create_or_update',\n"
        f"        display_name='{SPACE_NAME}',\n"
        f"        description='''{DESCRIPTION[:80]}...''',\n"
        f"        table_identifiers={TABLE_IDENTIFIERS},\n"
        f"        sample_questions={SAMPLE_QUESTIONS},\n"
        f"        warehouse_id='{WAREHOUSE_ID}',\n"
        "    )\n\n"
        "Or create it in the UI: Catalog → AI/BI Genie → Create Space."
    )

DEMAND_SPACE_ID = space["space_id"]
print(f"Found space: {SPACE_NAME} ({DEMAND_SPACE_ID})")
print(f"Space URL:  {w.config.host}/genie/rooms/{DEMAND_SPACE_ID}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Smoke test

# COMMAND ----------

import time

def ask_genie(space_id: str, question: str, timeout_sec: int = 120) -> dict:
    convo = w.api_client.do(
        "POST", f"/api/2.0/genie/spaces/{space_id}/start-conversation",
        body={"content": question},
    )
    conversation_id = convo["conversation_id"]
    message_id = convo["message_id"]
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        msg = w.api_client.do(
            "GET",
            f"/api/2.0/genie/spaces/{space_id}/conversations/{conversation_id}/messages/{message_id}",
        )
        if msg.get("status") in ("COMPLETED", "FAILED", "CANCELLED"):
            break
        time.sleep(2)
    sql, data, text = None, None, msg.get("content")
    for att in msg.get("attachments", []) or []:
        if "query" in att:
            sql = att["query"].get("query")
            try:
                qr = w.api_client.do(
                    "GET",
                    f"/api/2.0/genie/spaces/{space_id}/conversations/{conversation_id}/messages/{message_id}/attachments/{att['attachment_id']}/query-result",
                )
                data = qr.get("statement_response", {}).get("result", {}).get("data_array")
            except Exception as e:
                data = f"(query-result fetch failed: {e})"
        if "text" in att:
            text = att["text"].get("content")
    return {"status": msg.get("status"), "sql": sql, "data": data, "text": text}

answer = ask_genie(DEMAND_SPACE_ID, "Top 5 customers by total revenue in 2024.")
print(f"Status: {answer['status']}")
print(f"\nSQL:\n{answer['sql']}")
print(f"\nText:\n{answer['text']}")
print(f"\nFirst rows: {answer['data'][:5] if isinstance(answer['data'], list) else answer['data']}")

# COMMAND ----------

dbutils.jobs.taskValues.set(key="demand_space_id", value=DEMAND_SPACE_ID)
print(f"demand_space_id = {DEMAND_SPACE_ID}")

# COMMAND ----------

# MAGIC %md
# MAGIC ✅ Demand space created with conventions encoded in description and 5 sample questions. Both spaces are now ready for the benchmark in notebook **04**.
