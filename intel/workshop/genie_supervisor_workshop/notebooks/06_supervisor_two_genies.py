# Databricks notebook source
# MAGIC %md
# MAGIC # 06 — Multi-Agent Supervisor (Supply + Demand)
# MAGIC
# MAGIC **Goal:** Wrap the two Genie spaces in an Agent Bricks **Multi-Agent Supervisor (MAS)** so a business user can ask one question that crosses both domains and the supervisor routes / stitches the answer.
# MAGIC
# MAGIC **Why a supervisor:**
# MAGIC - Each Genie space stays small and tuned for its persona (good per-space accuracy).
# MAGIC - The supervisor handles routing and stitching, so users get one entry point.
# MAGIC - We can add a third "agent" (Knowledge Assistant on docs, UC Function for calculators, etc.) later without retraining the Genie spaces.
# MAGIC
# MAGIC **References**
# MAGIC - [Agent Bricks Multi-Agent Supervisor](https://docs.databricks.com/aws/en/generative-ai/agent-bricks/supervisor)
# MAGIC - [Mosaic AI agent endpoints](https://docs.databricks.com/aws/en/machine-learning/foundation-models/agents)

# COMMAND ----------

# MAGIC %pip install --quiet databricks-sdk==0.41.0
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

dbutils.widgets.text("supply_space_id", "")
dbutils.widgets.text("demand_space_id", "")
dbutils.widgets.text("supervisor_name", "corp_planning_supervisor")
dbutils.widgets.text("supervisor_endpoint_name", "")

SUPPLY_SPACE_ID = (dbutils.widgets.get("supply_space_id")
                   or dbutils.jobs.taskValues.get(taskKey="genie_supply", key="supply_space_id", default=None))
DEMAND_SPACE_ID = (dbutils.widgets.get("demand_space_id")
                   or dbutils.jobs.taskValues.get(taskKey="genie_demand", key="demand_space_id", default=None))
SUPERVISOR_NAME = dbutils.widgets.get("supervisor_name")
SUPERVISOR_ENDPOINT_NAME = dbutils.widgets.get("supervisor_endpoint_name") or None

assert SUPPLY_SPACE_ID and DEMAND_SPACE_ID, "Run notebooks 02 + 03 first."
print(f"Supply space:    {SUPPLY_SPACE_ID}")
print(f"Demand space:    {DEMAND_SPACE_ID}")
print(f"Supervisor name: {SUPERVISOR_NAME}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. Define the supervisor

# COMMAND ----------

DESCRIPTION = """Corporate Planning supervisor: routes natural-language questions across two specialized Genie spaces (Supply and Demand). Use when a question may touch yield/capacity/fab data AND/OR forecast/orders/customers data — the supervisor picks the right space, or queries both and stitches the answer."""

INSTRUCTIONS = """You orchestrate two specialized agents:

1. **supply_genie** — yield, capacity, fab utilization, planned wafer starts, bin distribution. Use for questions about manufacturing output, yield miss, or oversubscribed fabs.

2. **demand_genie** — customer orders, demand forecast, fulfillment rate, revenue. Use for questions about customer segments, regions, unfulfilled demand, or forecast accuracy on the demand side.

ROUTING RULES:
- If the question is purely about yield, fab, capacity, wafer starts, or bin distribution → use supply_genie only.
- If the question is purely about orders, forecast, customers, fulfillment, or revenue → use demand_genie only.
- If the question crosses both domains (e.g. "are products with bad yield also short on demand?", "how does forecast demand compare to fab capacity?"), call BOTH and stitch the answer.
- When stitching, identify the join key (typically product_id, product_family, or BU) and reconcile in your final answer.

For multi-step questions, plan the steps before calling agents. Always ground numerical claims in agent-returned data, not your priors."""

AGENTS = [
    {
        "name": "supply_genie",
        "description": (
            "Genie space for supply/manufacturing: yield, fab capacity, planned wafer starts, "
            "bin distribution. Has tables fact_yield, fact_capacity, fact_supply_plan plus "
            "mv_yield_performance and mv_capacity_utilization metric views. Use for any question "
            "about fab output, yield variance, oversubscription, or wafer starts."
        ),
        "genie_space_id": SUPPLY_SPACE_ID,
    },
    {
        "name": "demand_genie",
        "description": (
            "Genie space for demand/commercial: customer orders, demand forecast, fulfillment "
            "rates, revenue. Has tables fact_orders, fact_demand_forecast, dim_customer plus "
            "mv_demand_fulfillment metric view. Use for any question about customer segments, regions, "
            "unfulfilled demand, fulfillment rate, or forecast accuracy on the demand side."
        ),
        "genie_space_id": DEMAND_SPACE_ID,
    },
]

EXAMPLES = [
    {
        "question": "Which products are experiencing the largest yield variance from forecast?",
        "guideline": "This is a pure yield question. Route to supply_genie only.",
    },
    {
        "question": "Which customer segments have the highest unfulfilled demand?",
        "guideline": "Pure demand question. Route to demand_genie only.",
    },
    {
        "question": (
            "For the next 2-4 quarters, what is the demand forecast by BU and how does it compare "
            "to capacity loading by BU? Are any BUs at risk?"
        ),
        "guideline": (
            "Crosses both domains. Call demand_genie for forecast by BU/quarter, supply_genie for "
            "capacity utilization by BU/quarter, then reconcile by BU and quarter to identify "
            "oversubscribed BUs."
        ),
    },
    {
        "question": (
            "For 2025Q3, identify products with worst yield variance and check if those same "
            "products have high unfulfilled demand for that quarter."
        ),
        "guideline": (
            "Crosses both domains. Call supply_genie for top yield-variance products in 2025Q3, "
            "demand_genie for top unfulfilled-demand products in 2025Q3, then intersect on product_id "
            "or product_family."
        ),
    },
]

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Bootstrap step (one-time): create the supervisor via MCP
# MAGIC
# MAGIC Multi-Agent Supervisor (MAS) creation is not yet in the public Databricks SDK / REST surface. The reliable programmatic path today is the **`manage_mas` MCP tool** (Databricks Vibe / Claude Code). Run this once before the workshop:
# MAGIC
# MAGIC ```python
# MAGIC manage_mas(
# MAGIC     action="create_or_update",
# MAGIC     name="corp_planning_supervisor",
# MAGIC     description="<see DESCRIPTION below>",
# MAGIC     instructions="<see INSTRUCTIONS below>",
# MAGIC     agents=<AGENTS below — replace genie_space_id values>,
# MAGIC     examples=<EXAMPLES below>,
# MAGIC )
# MAGIC ```
# MAGIC
# MAGIC The cell below uses the public **Mosaic AI Serving Endpoints** API to find the supervisor's serving endpoint and verify it's healthy.

# COMMAND ----------

from databricks.sdk import WorkspaceClient

w = WorkspaceClient()

def find_supervisor_endpoint(supervisor_name: str, explicit_endpoint_name: str | None = None):
    """Find the Mosaic AI serving endpoint backing the supervisor.
    1) If `explicit_endpoint_name` is provided, look that up directly.
    2) Else search for `mas-*-endpoint` endpoints created by the current user. Among those,
       pick the most recently created one (heuristic — the MAS create step happens just before
       this notebook in the bundle, so newest is right).
    Pass --supervisor_endpoint_name explicitly if you have multiple in-flight supervisors.
    """
    if explicit_endpoint_name:
        try:
            return w.serving_endpoints.get(explicit_endpoint_name)
        except Exception:
            return None
    me = w.current_user.me().user_name
    candidates = [
        ep for ep in w.serving_endpoints.list()
        if (ep.name or "").startswith("mas-") and (ep.creator or "") == me
    ]
    if not candidates:
        return None
    candidates.sort(key=lambda e: e.creation_timestamp or 0, reverse=True)
    return candidates[0]

# COMMAND ----------

endpoint = find_supervisor_endpoint(SUPERVISOR_NAME, SUPERVISOR_ENDPOINT_NAME)
if endpoint is None:
    raise RuntimeError(
        f"Supervisor '{SUPERVISOR_NAME}' has no serving endpoint yet.\n\n"
        "Bootstrap with the manage_mas MCP tool (from Claude Code):\n\n"
        "    manage_mas(\n"
        f"        action='create_or_update',\n"
        f"        name='{SUPERVISOR_NAME}',\n"
        "        description='<see DESCRIPTION>',\n"
        "        instructions='<see INSTRUCTIONS>',\n"
        "        agents=<see AGENTS>,\n"
        "        examples=<see EXAMPLES>,\n"
        "    )\n\n"
        "Or create in the Agent Bricks UI."
    )

print(f"Found endpoint: {endpoint.name}")
print(f"Endpoint URL:   {w.config.host}/ml/endpoints/{endpoint.name}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. Wait for the supervisor's serving endpoint to be READY
# MAGIC
# MAGIC The supervisor is exposed as a Mosaic AI **agent serving endpoint**. First-time provisioning takes 3–8 minutes.

# COMMAND ----------

import time

deadline = time.time() + 60 * 8
while time.time() < deadline:
    endpoint = find_supervisor_endpoint(SUPERVISOR_NAME)
    state = endpoint.state if endpoint else None
    ready = (state.ready.value if (state and state.ready) else None)
    print(f"endpoint={endpoint.name if endpoint else None}  ready={ready}")
    if ready == "READY":
        break
    time.sleep(20)
else:
    print("Endpoint did not reach READY in 8 min — proceed but smoke test may fail.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. Smoke-test the supervisor with three questions
# MAGIC
# MAGIC Each test demonstrates a different routing path:
# MAGIC 1. **Pure supply** — should hit only `supply_genie`.
# MAGIC 2. **Pure demand** — should hit only `demand_genie`.
# MAGIC 3. **Cross-domain** — should call both and reconcile.

# COMMAND ----------

def query_supervisor(endpoint_name: str, question: str) -> dict:
    return w.serving_endpoints.query(
        name=endpoint_name,
        messages=[{"role": "user", "content": question}],
    ).as_dict()

if endpoint and endpoint.state and endpoint.state.ready and endpoint.state.ready.value == "READY":
    Q1 = "Which products had the worst yield variance in 2025Q3?"
    Q2 = "Top 5 customer segments by unfulfilled demand in 2025."
    Q3 = "For 2025Q3, identify products with the worst yield variance and check whether those products also appear in the top unfulfilled-demand list for 2025Q3."
    for label, q in [("Q1 supply-only", Q1), ("Q2 demand-only", Q2), ("Q3 cross-domain", Q3)]:
        print(f"\n=== {label}: {q} ===")
        try:
            r = query_supervisor(endpoint.name, q)
            content = (r.get("choices") or [{}])[0].get("message", {}).get("content", "")
            print(content[:2000])
        except Exception as e:
            print(f"FAILED: {e}")
else:
    print("Skipping smoke test — endpoint not READY.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. Pass endpoint_name downstream

# COMMAND ----------

if endpoint:
    dbutils.jobs.taskValues.set(key="supervisor_endpoint_name", value=endpoint.name)

# COMMAND ----------

# MAGIC %md
# MAGIC ✅ **Done.** Two Genies + one supervisor + one chat endpoint.
# MAGIC
# MAGIC ➡️ Notebook **07** publishes the supervisor + each Genie space to **Databricks One** for the business audience.
