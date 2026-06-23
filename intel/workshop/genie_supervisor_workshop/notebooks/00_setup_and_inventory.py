# Databricks notebook source
# MAGIC %md
# MAGIC # 00 — Setup & Inventory
# MAGIC
# MAGIC **Goal:** Authenticate, inspect the bound corp-planning UC schema, and pick the starter table set per Genie best-practice (≤5–7 tables per space, fact + supporting dims).
# MAGIC
# MAGIC **What we cover**
# MAGIC 1. Resolve workspace + warehouse + user identity.
# MAGIC 2. List all tables in the schema, with row counts and table comments.
# MAGIC 3. Print column-level COMMENTs (these become the de-facto Genie hints).
# MAGIC 4. Decide which tables go into the **Supply** vs **Demand** Genie spaces.
# MAGIC
# MAGIC > **Best-practice anchor:** *Start small. ≤5 tables, well-described columns, before you add instructions or sample queries.* — [Genie best practices](https://docs.databricks.com/aws/en/genie/best-practices)

# COMMAND ----------

# MAGIC %pip install --quiet databricks-sdk==0.41.0 mlflow>=3.0.0
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

dbutils.widgets.text("catalog", "main")
dbutils.widgets.text("schema", "intel_corp_planning_chp")
dbutils.widgets.text("warehouse_id", "")

CATALOG = dbutils.widgets.get("catalog")
SCHEMA = dbutils.widgets.get("schema")
WAREHOUSE_ID = dbutils.widgets.get("warehouse_id") or None

print(f"Catalog: {CATALOG}")
print(f"Schema:  {SCHEMA}")
print(f"Warehouse: {WAREHOUSE_ID or '(auto-select)'}")

# COMMAND ----------

from databricks.sdk import WorkspaceClient

w = WorkspaceClient()
me = w.current_user.me()
print(f"Connected as: {me.user_name}")
print(f"Workspace:    {w.config.host}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. Pick / resolve a serverless SQL warehouse
# MAGIC
# MAGIC Genie + metric views need a Pro or Serverless SQL warehouse. We use serverless for the workshop so cold-starts are fast.

# COMMAND ----------

if not WAREHOUSE_ID:
    candidates = [
        wh for wh in w.warehouses.list()
        if wh.enable_serverless_compute and wh.state.value == "RUNNING"
    ]
    if not candidates:
        candidates = [wh for wh in w.warehouses.list() if wh.enable_serverless_compute]
    if not candidates:
        raise RuntimeError("No serverless SQL warehouse found. Create one or pass warehouse_id.")
    WAREHOUSE_ID = candidates[0].id
    print(f"Auto-selected warehouse: {candidates[0].name} ({WAREHOUSE_ID})")
else:
    wh = w.warehouses.get(WAREHOUSE_ID)
    print(f"Using warehouse: {wh.name} ({WAREHOUSE_ID})")

# Persist for downstream notebooks via task values
dbutils.jobs.taskValues.set(key="warehouse_id", value=WAREHOUSE_ID)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Inventory the schema

# COMMAND ----------

tables_df = spark.sql(f"SHOW TABLES IN {CATALOG}.{SCHEMA}").toPandas()
print(f"Tables in {CATALOG}.{SCHEMA}: {len(tables_df)}")
display(tables_df)

# COMMAND ----------

# Pull row count + comment for each table
rows = []
for t in tables_df["tableName"]:
    fq = f"{CATALOG}.{SCHEMA}.{t}"
    n = spark.sql(f"SELECT COUNT(*) AS n FROM {fq}").collect()[0]["n"]
    comment = (
        spark.sql(f"DESCRIBE TABLE EXTENDED {fq}")
        .where("col_name = 'Comment'")
        .select("data_type")
        .collect()
    )
    rows.append({
        "table": t,
        "rows": n,
        "comment": comment[0]["data_type"] if comment else "",
    })

import pandas as pd
inventory = pd.DataFrame(rows).sort_values("table")
display(inventory)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. Column-level COMMENTs
# MAGIC
# MAGIC Genie reads these. Missing or vague comments are the #1 cause of bad SQL generation. Notebook **01** authors metric views and reinforces these comments with `COMMENT ON COLUMN` statements.

# COMMAND ----------

for t in tables_df["tableName"]:
    fq = f"{CATALOG}.{SCHEMA}.{t}"
    print(f"\n=== {fq} ===")
    cols = spark.sql(f"DESCRIBE TABLE {fq}").toPandas()
    cols = cols[~cols["col_name"].str.startswith("#")]
    display(cols[["col_name", "data_type", "comment"]])

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. Genie space scoping decision
# MAGIC
# MAGIC Genie best-practice is to keep each space focused: **one persona, ≤5–7 tables, one fact + supporting dims.** We split Corp Planning into two spaces:
# MAGIC
# MAGIC ### Supply Genie — for ops planners
# MAGIC | Table | Role |
# MAGIC |---|---|
# MAGIC | `fact_supply_plan` | fact: planned wafer starts / die / units |
# MAGIC | `fact_capacity` | fact: capacity vs loaded by BU/fab |
# MAGIC | `fact_yield` | fact: actual vs forecast yield + bin distribution |
# MAGIC | `dim_fab` | dim |
# MAGIC | `dim_product` | dim |
# MAGIC | `dim_business_unit` | dim |
# MAGIC | `dim_quarter` | dim |
# MAGIC
# MAGIC ### Demand Genie — for sales / commercial planners
# MAGIC | Table | Role |
# MAGIC |---|---|
# MAGIC | `fact_demand_forecast` | fact: rolling forecast |
# MAGIC | `fact_orders` | fact: orders + fulfillment + revenue |
# MAGIC | `dim_customer` | dim |
# MAGIC | `dim_product` | dim |
# MAGIC | `dim_business_unit` | dim |
# MAGIC | `dim_quarter` | dim |
# MAGIC
# MAGIC `dim_product`, `dim_business_unit`, `dim_quarter` appear in both spaces — that's expected. Spaces share dims; they don't share facts.
# MAGIC
# MAGIC ### Why split?
# MAGIC - Different audiences (ops vs commercial) ask different questions. A space tuned for both ends up tuned for neither.
# MAGIC - Smaller schemas mean fewer wrong-table joins and faster SQL gen.
# MAGIC - The **Supervisor agent** in notebook 06 stitches the two spaces back together when a question crosses domains (e.g. "are products with bad yield also short on demand?").

# COMMAND ----------

SUPPLY_TABLES = [
    f"{CATALOG}.{SCHEMA}.fact_supply_plan",
    f"{CATALOG}.{SCHEMA}.fact_capacity",
    f"{CATALOG}.{SCHEMA}.fact_yield",
    f"{CATALOG}.{SCHEMA}.dim_fab",
    f"{CATALOG}.{SCHEMA}.dim_product",
    f"{CATALOG}.{SCHEMA}.dim_business_unit",
    f"{CATALOG}.{SCHEMA}.dim_quarter",
]

DEMAND_TABLES = [
    f"{CATALOG}.{SCHEMA}.fact_demand_forecast",
    f"{CATALOG}.{SCHEMA}.fact_orders",
    f"{CATALOG}.{SCHEMA}.dim_customer",
    f"{CATALOG}.{SCHEMA}.dim_product",
    f"{CATALOG}.{SCHEMA}.dim_business_unit",
    f"{CATALOG}.{SCHEMA}.dim_quarter",
]

print("Supply space:", *SUPPLY_TABLES, sep="\n  ")
print()
print("Demand space:", *DEMAND_TABLES, sep="\n  ")

dbutils.jobs.taskValues.set(key="supply_tables", value=SUPPLY_TABLES)
dbutils.jobs.taskValues.set(key="demand_tables", value=DEMAND_TABLES)

# COMMAND ----------

# MAGIC %md
# MAGIC ✅ **Done.** Next: notebook **01** authors metric views and tightens column comments — the semantic layer that makes Genie generate correct SQL.
