# Databricks notebook source
# MAGIC %md
# MAGIC # Step 4 — Text instructions (sparingly)
# MAGIC
# MAGIC Public best-practice rule of thumb:
# MAGIC > **SQL expressions > example SQL queries > text instructions.**
# MAGIC
# MAGIC Text instructions are the lowest-leverage curation lever. They're mostly
# MAGIC useful for things SQL can't capture:
# MAGIC - units of measure
# MAGIC - domain glossary
# MAGIC - clarification triggers ("if user doesn't specify a quarter, ask")
# MAGIC - response formatting

# COMMAND ----------

# MAGIC %pip install -q databricks-sdk
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

import json, requests
from databricks.sdk.core import Config

cfg = Config()
HOST  = cfg.host.rstrip("/")
TOKEN = cfg.token
HEADERS = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}

space_id = dbutils.jobs.taskValues.get(taskKey="01_create_genie_programmatic",
                                       key="genie_space_id",
                                       default=None,
                                       debugValue=None)
if not space_id:
    r = requests.get(f"{HOST}/api/2.0/genie/spaces", headers=HEADERS,
                     params={"page_size": 100})
    for s in r.json().get("spaces", []):
        if s.get("title") == "intel-corp-planning":
            space_id = s["space_id"]; break

# COMMAND ----------

GENERAL_INSTRUCTIONS = """
You are answering questions about Intel's corporate planning data: supply, demand,
yield/binning, and capacity loading.

Domain glossary:
- BU = Business Unit. The five BUs are CCG (Client Computing), DCAI (Data Center & AI),
  NEX (Network & Edge), FOUNDRY, and MOBILEYE.
- Yield variance = actual yield % - forecast yield %. Negative = underperforming forecast.
- Bin = post-test sort. Bin A is premium, B standard, C value.
- Unfulfilled demand = ordered_units - fulfilled_units, not just open orders.
- "Next N quarters" means the next N quarters where dim_quarter.is_future = true,
  ordered by start_date.

Units:
- Revenue figures are in USD. Use millions when answering executives, raw USD when answering analysts.
- Capacity is measured in wafer starts.
- Yield is a percentage 0-100. Variance is in percentage points (pp).

Defaults to use when the user is vague:
- "Recent" or "lately" -> last 4 closed quarters.
- "Forward" or "outlook" -> next 4 future quarters.
- "Major BU" or "BU" alone -> all 5 BUs.

Prefer metric views (mv_orders, mv_yield, mv_demand, mv_capacity) over the underlying
fact tables. They have the canonical metric definitions.
"""

CLARIFICATION_INSTRUCTIONS = """
When users ask about yield, binning, or capacity but don't specify a time range,
ask: "Which quarters should I look at — last 4 closed quarters, next 4 future
quarters, or a specific range?"

When users ask about "demand" without specifying forecast vs orders, ask:
"Are you looking at the demand forecast (what we expect to sell) or actual orders
(what customers committed to)?"

When users ask "by BU" without listing BUs, default to showing all 5 BUs unless
the result set is too large.
"""

SUMMARY_INSTRUCTIONS = """
When summarizing results:
- Lead with the headline number, then the breakdown.
- Call out outliers (values > 2 sigma from the rest) explicitly.
- For yield variance, always show whether it's positive (over forecast) or negative (under).
- For capacity utilization above 95%, flag as "oversubscribed".
"""

# COMMAND ----------

# General instructions go on the space itself.
def update_space_instructions(space_id, text):
    r = requests.patch(f"{HOST}/api/2.0/genie/spaces/{space_id}",
                       headers=HEADERS,
                       data=json.dumps({"instructions": text}))
    r.raise_for_status()
    return r.json()

combined = "\n\n".join([
    GENERAL_INSTRUCTIONS.strip(),
    "## Clarification policy\n" + CLARIFICATION_INSTRUCTIONS.strip(),
    "## Summary policy\n"        + SUMMARY_INSTRUCTIONS.strip(),
])
update_space_instructions(space_id, combined)
print(f"Updated instructions on {space_id}.")

# COMMAND ----------

# MAGIC %md
# MAGIC ### Why this is *last* in the curation order
# MAGIC
# MAGIC If you start with text instructions you'll spend hours wordsmithing prose
# MAGIC that Genie partly ignores. SQL expressions and verified queries are
# MAGIC unambiguous and measurable. Text instructions polish the rough edges
# MAGIC (units, glossary, when to ask for clarification) — they don't fix joins
# MAGIC or metrics.
