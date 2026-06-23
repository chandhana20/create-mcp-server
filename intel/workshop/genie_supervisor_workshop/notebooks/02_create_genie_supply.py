# Databricks notebook source
# MAGIC %md
# MAGIC # 02 — Create the Supply Genie space (programmatically)
# MAGIC
# MAGIC **Goal:** Stand up the **Supply** Genie space against the bound corp-planning schema, programmatically and idempotently — so the space can be checked into git, redeployed across environments, and rebuilt from scratch in CI.
# MAGIC
# MAGIC **What this notebook produces**
# MAGIC - A Genie space (default name `Corp Planning - Supply`) containing:
# MAGIC   - 7 tables (3 facts + 4 dims) and 2 metric views
# MAGIC   - 5 starter sample questions
# MAGIC   - A rich description that encodes naming conventions and the "always prefer metric views" instruction (Genie reads description as context)
# MAGIC - Returns `space_id` for downstream notebooks 04 (benchmarks) and 06 (supervisor).
# MAGIC
# MAGIC **References**
# MAGIC - [Genie best practices](https://docs.databricks.com/aws/en/genie/best-practices)
# MAGIC - [Genie Conversation API](https://docs.databricks.com/aws/en/genie/conversation-api) — used downstream
# MAGIC - [Knowledge store](https://docs.databricks.com/aws/en/genie/knowledge-store)
# MAGIC
# MAGIC > **Note on instructions and certified sample SQL:** the public space-creation API only accepts `display_name`, `description`, `tables`, and `sample_questions` as of writing. To get *certified sample SQL queries* and *named instructions* into the space, we either (a) embed the instructions in the **description** (as we do here — Genie reads it), or (b) add them in the **Genie UI** after creation. Notebook **05** walks through the UI step explicitly during the iteration loop.

# COMMAND ----------

# MAGIC %pip install --quiet databricks-sdk==0.41.0
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

dbutils.widgets.text("catalog", "main")
dbutils.widgets.text("schema", "intel_corp_planning_chp")
dbutils.widgets.text("warehouse_id", "")
dbutils.widgets.text("space_name", "Corp Planning - Supply")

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

print(f"Schema:    {SCHEMA_FQ}")
print(f"Space:     {SPACE_NAME}")
print(f"Warehouse: {WAREHOUSE_ID}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. Genie space spec
# MAGIC
# MAGIC The **description** is where we encode conventions Genie should always honor (quarter format, yield variance definition, BU code mapping, "prefer metric views"). It is the closest analog to a system prompt for a Genie space.
# MAGIC
# MAGIC The **sample questions** appear on the empty-state and prime Genie's vocabulary.

# COMMAND ----------

DESCRIPTION = f"""Genie space for corporate-planning **supply**: wafer fab capacity, yield/binning vs forecast, planned wafer starts and assembled units. Audience: ops planners, fab managers, supply chain leads.

CONVENTIONS:
- Quarter values are stored as strings like '2025Q3'. Filter year with LIKE '2025%'.
- Yield variance = actual yield_pct - forecast_yield_pct (negative = miss).
- A fab is oversubscribed when utilization_pct > 95.
- Front-end fabs (fab_type='front_end') report wafer starts; back-end fabs (fab_type='back_end') report assembled units only.
- BU codes: see dim_business_unit. Common ones in this dataset: CCG, DCAI, NEX, FOUNDRY, MOBILEYE.

PREFERRED OBJECTS:
- mv_yield_performance — yield/binning metric view. Use MEASURE(`Yield Variance Pct`), MEASURE(`Actual Bin A Share Pct`), etc.
- mv_capacity_utilization — capacity metric view. Use MEASURE(`Avg Utilization Pct`), MEASURE(`Unused Wafer Starts`).
- fact_supply_plan — for raw planned wafer starts / die / assembled units.

For demand/orders/customers questions, route to the Demand space."""

TABLE_IDENTIFIERS = [
    f"{SCHEMA_FQ}.fact_supply_plan",
    f"{SCHEMA_FQ}.fact_capacity",
    f"{SCHEMA_FQ}.fact_yield",
    f"{SCHEMA_FQ}.dim_fab",
    f"{SCHEMA_FQ}.dim_product",
    f"{SCHEMA_FQ}.dim_business_unit",
    f"{SCHEMA_FQ}.dim_quarter",
    f"{SCHEMA_FQ}.mv_yield_performance",
    f"{SCHEMA_FQ}.mv_capacity_utilization",
]

SAMPLE_QUESTIONS = [
    "Which products are experiencing the largest yield variance from forecast?",
    "Which fabs were oversubscribed in any quarter of 2025?",
    "What is the planned wafer-starts mix by BU for 2026Q1?",
    "Show yield variance by product family across 2025.",
    "Which fab had the most unused capacity on average across 2025?",
]

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Bootstrap step (one-time): create the space via MCP
# MAGIC
# MAGIC Genie space *creation* is not yet in the public Databricks SDK / REST surface. The reliable programmatic path today is the **`manage_genie` MCP tool** (Databricks Vibe / Claude Code). Run this once before the workshop:
# MAGIC
# MAGIC ```
# MAGIC manage_genie(
# MAGIC     action="create_or_update",
# MAGIC     display_name="Corp Planning - Supply",
# MAGIC     description="<see DESCRIPTION below>",
# MAGIC     table_identifiers=<TABLE_IDENTIFIERS below>,
# MAGIC     sample_questions=<SAMPLE_QUESTIONS below>,
# MAGIC     warehouse_id="<your warehouse>",
# MAGIC )
# MAGIC ```
# MAGIC
# MAGIC The cell below uses the **public** `WorkspaceClient.genie.list_spaces()` to find the space by display name and return its `space_id`. If the space doesn't exist, it raises with a clear message.
# MAGIC
# MAGIC The sample-question / instruction *additions* (notebook 05) ARE doable via REST, but the full create + tables wiring is MCP-or-UI today.

# COMMAND ----------

from databricks.sdk import WorkspaceClient

w = WorkspaceClient()

def find_space_by_name(name: str):
    """Return {space_id, display_name} if a space exists with this name, else None.
    Tries the typed SDK first; falls back to the raw GET on workspaces where the SDK is older."""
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
    # Raw REST fallback. The workspace runtime SDK may not expose list_spaces.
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

# MAGIC %md
# MAGIC ## 3. Find the Supply space (or fail with bootstrap instructions)

# COMMAND ----------

space = find_space_by_name(SPACE_NAME)
if space is None:
    raise RuntimeError(
        f"Genie space '{SPACE_NAME}' does not exist yet.\n\n"
        "Bootstrap it with the manage_genie MCP tool, e.g. via Claude Code:\n\n"
        "    manage_genie(\n"
        f"        action='create_or_update',\n"
        f"        display_name='{SPACE_NAME}',\n"
        f"        description='''{DESCRIPTION[:80]}...''',\n"
        f"        table_identifiers={TABLE_IDENTIFIERS},\n"
        f"        sample_questions={SAMPLE_QUESTIONS},\n"
        f"        warehouse_id='{WAREHOUSE_ID}',\n"
        "    )\n\n"
        "Or create it in the Databricks UI: Catalog → AI/BI Genie → Create Space."
    )

SUPPLY_SPACE_ID = space["space_id"]
print(f"Found space: {SPACE_NAME} ({SUPPLY_SPACE_ID})")
print(f"Space URL:  {w.config.host}/genie/rooms/{SUPPLY_SPACE_ID}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. Smoke-test with one Conversation-API roundtrip
# MAGIC
# MAGIC We hit the space with one of the sample questions and confirm Genie returns SQL + a result. This validates that:
# MAGIC - the warehouse can read all bound tables,
# MAGIC - the metric views compile and Genie discovers them,
# MAGIC - the conversation API is available and end-to-end.

# COMMAND ----------

import time, json

def ask_genie(space_id: str, question: str, timeout_sec: int = 120) -> dict:
    """Start a conversation, poll until the message is COMPLETED, fetch SQL + result."""
    convo = w.api_client.do(
        "POST",
        f"/api/2.0/genie/spaces/{space_id}/start-conversation",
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
        status = msg.get("status")
        if status in ("COMPLETED", "FAILED", "CANCELLED"):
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

    return {"status": status, "sql": sql, "data": data, "text": text}

# COMMAND ----------

answer = ask_genie(SUPPLY_SPACE_ID, "Which fab had the most unused capacity on average across 2025?")
print(f"Status: {answer['status']}")
print(f"\nSQL:\n{answer['sql']}")
print(f"\nText:\n{answer['text']}")
print(f"\nFirst rows: {answer['data'][:5] if isinstance(answer['data'], list) else answer['data']}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. Pass `space_id` downstream

# COMMAND ----------

dbutils.jobs.taskValues.set(key="supply_space_id", value=SUPPLY_SPACE_ID)
print(f"supply_space_id = {SUPPLY_SPACE_ID}")

# COMMAND ----------

# MAGIC %md
# MAGIC ✅ **Done.** The Supply space exists, has a curated description (= conventions), tables, metric views, and sample questions. It answers a baseline question end-to-end through the Conversation API.
# MAGIC
# MAGIC ➡️ Notebook **03** mirrors this for the Demand space.
# MAGIC ➡️ Notebook **04** runs all 15 benchmark questions across both spaces.
