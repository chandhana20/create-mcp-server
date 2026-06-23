# Databricks notebook source
# MAGIC %md
# MAGIC # 05 — Iterate on Genie (the lift-driven loop)
# MAGIC
# MAGIC **Goal:** Show the *iteration story*. Take the failures from notebook 04, apply best-practice fixes one at a time, rerun the benchmark, and visualize lift in MLflow.
# MAGIC
# MAGIC **The 5 iteration stages we walk through**
# MAGIC
# MAGIC | Stage | Fix | Where it goes | Expected impact |
# MAGIC |---|---|---|---|
# MAGIC | v1 | Baseline (notebook 04 already ran this) | — | starting point |
# MAGIC | v2 | Tighten **column COMMENTs** for any column Genie picked the wrong one of | `COMMENT ON COLUMN` | helps disambiguation |
# MAGIC | v3 | Add **certified sample SQL queries** to each space (UI step) | Genie UI → Sample Queries | best ROI; teaches preferred joins/measures |
# MAGIC | v4 | Add **named instructions** in the Genie UI | Genie UI → Instructions | encodes business rules |
# MAGIC | v5 | Add **Knowledge Store entries** for terminology/glossary | UC Knowledge Store | covers acronyms and "what does X mean" |
# MAGIC
# MAGIC Each stage logs a fresh MLflow run (`v2_comments`, `v3_sample_queries`, `v4_instructions`, `v5_knowledge_store`). Open the experiment to compare.
# MAGIC
# MAGIC **References**
# MAGIC - [Genie best practices](https://docs.databricks.com/aws/en/genie/best-practices)
# MAGIC - [Genie knowledge store](https://docs.databricks.com/aws/en/genie/knowledge-store)
# MAGIC - [Genie sample / certified queries](https://docs.databricks.com/aws/en/genie/best-practices#certified-sample-sql-queries)

# COMMAND ----------

# MAGIC %pip install --quiet databricks-sdk==0.41.0
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

dbutils.widgets.text("catalog", "main")
dbutils.widgets.text("schema", "intel_corp_planning_chp")
dbutils.widgets.text("supply_space_id", "")
dbutils.widgets.text("demand_space_id", "")

CATALOG = dbutils.widgets.get("catalog")
SCHEMA = dbutils.widgets.get("schema")
SCHEMA_FQ = f"{CATALOG}.{SCHEMA}"
SUPPLY_SPACE_ID = (dbutils.widgets.get("supply_space_id")
                   or dbutils.jobs.taskValues.get(taskKey="genie_supply", key="supply_space_id", default=None))
DEMAND_SPACE_ID = (dbutils.widgets.get("demand_space_id")
                   or dbutils.jobs.taskValues.get(taskKey="genie_demand", key="demand_space_id", default=None))

assert SUPPLY_SPACE_ID and DEMAND_SPACE_ID, "Run notebooks 02 and 03 first."

from databricks.sdk import WorkspaceClient
w = WorkspaceClient()
host = w.config.host
print(f"Supply: {host}/genie/rooms/{SUPPLY_SPACE_ID}")
print(f"Demand: {host}/genie/rooms/{DEMAND_SPACE_ID}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## v2 — Tighten column COMMENTs based on baseline failures
# MAGIC
# MAGIC Look at the `genie_benchmark_runs` table from notebook 04. For any question where `result_match_score < 1.0`, eyeball the `genie_sql`. Common pattern: Genie picked `forecast_units` when the user asked about *actual orders*, or used `bin_a_units` raw instead of the share. Tighten the comments to remove the ambiguity.
# MAGIC
# MAGIC Below are the high-leverage comment updates we typically need on this dataset. Re-run them; they're idempotent.

# COMMAND ----------

V2_COMMENTS = [
    # Make "demand" vs "orders" unambiguous
    f"COMMENT ON COLUMN {SCHEMA_FQ}.fact_demand_forecast.forecast_units IS "
    "'Forecasted units of demand. NOT the same as ordered_units (which is on fact_orders). "
    "When a user says \"forecasted demand\", use this; when they say \"actual orders\" or \"actual demand\", use fact_orders.ordered_units.'",

    f"COMMENT ON COLUMN {SCHEMA_FQ}.fact_orders.ordered_units IS "
    "'Customer-requested units on the order — the actual order quantity. Use this for \"orders\", \"actual demand\", or unfulfilled-demand calculations.'",

    # Yield vs forecast yield framing
    f"COMMENT ON COLUMN {SCHEMA_FQ}.fact_yield.yield_pct IS "
    "'ACTUAL yield % for the lot. Pair with forecast_yield_pct to compute variance. Higher is better.'",

    # Bin share calculation guidance
    f"COMMENT ON COLUMN {SCHEMA_FQ}.fact_yield.bin_a_units IS "
    "'Premium-bin units. To get the SHARE, compute bin_a_units / (bin_a_units + bin_b_units + bin_c_units) — do NOT divide by total wafers or total die.'",
]

for c in V2_COMMENTS:
    spark.sql(c)
print(f"v2: applied {len(V2_COMMENTS)} comment updates.")
print("\nNow rerun notebook 04 with iteration_label='v2_comments' to score the lift.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## v3 — Add certified sample SQL queries (Genie UI step)
# MAGIC
# MAGIC Sample queries are the single biggest accuracy lever. The Genie public space-creation API doesn't accept them yet, so this stage is a **UI step**. Add the queries below to each space:
# MAGIC
# MAGIC ### Supply space — open: `{host}/genie/rooms/{SUPPLY_SPACE_ID}` → Sample Queries → New
# MAGIC
# MAGIC ```sql
# MAGIC -- Title: Yield variance by product family (annual)
# MAGIC -- Question: "Show yield variance by product family across 2025."
# MAGIC SELECT `Product Family`,
# MAGIC        MEASURE(`Avg Actual Yield Pct`)   AS actual,
# MAGIC        MEASURE(`Avg Forecast Yield Pct`) AS forecast,
# MAGIC        MEASURE(`Yield Variance Pct`)     AS variance
# MAGIC FROM main.intel_corp_planning_chp.mv_yield_performance
# MAGIC WHERE `Year` = '2025'
# MAGIC GROUP BY ALL
# MAGIC ORDER BY variance ASC;
# MAGIC ```
# MAGIC
# MAGIC ```sql
# MAGIC -- Title: Oversubscribed fabs in a given year
# MAGIC -- Question: "Which fabs were oversubscribed in 2025?"
# MAGIC SELECT `Fab Name`, `Target Quarter`, MEASURE(`Avg Utilization Pct`) AS utilization
# MAGIC FROM main.intel_corp_planning_chp.mv_capacity_utilization
# MAGIC WHERE `Target Quarter` LIKE '2025%'
# MAGIC GROUP BY ALL
# MAGIC HAVING utilization > 95
# MAGIC ORDER BY utilization DESC;
# MAGIC ```
# MAGIC
# MAGIC ```sql
# MAGIC -- Title: Planned wafer starts by BU for a target quarter
# MAGIC -- Question: "What is the planned wafer-starts mix by BU for 2026Q1?"
# MAGIC SELECT bu.bu_name, SUM(sp.planned_wafer_starts) AS planned_wafer_starts
# MAGIC FROM main.intel_corp_planning_chp.fact_supply_plan sp
# MAGIC JOIN main.intel_corp_planning_chp.dim_product p USING (product_id)
# MAGIC JOIN main.intel_corp_planning_chp.dim_business_unit bu USING (bu_code)
# MAGIC WHERE sp.target_quarter = '2026Q1'
# MAGIC GROUP BY bu.bu_name
# MAGIC ORDER BY planned_wafer_starts DESC;
# MAGIC ```
# MAGIC
# MAGIC ### Demand space — open: `{host}/genie/rooms/{DEMAND_SPACE_ID}` → Sample Queries → New
# MAGIC
# MAGIC ```sql
# MAGIC -- Title: Unfulfilled demand by segment + product family
# MAGIC -- Question: "Which customer segments and product families have the highest unfulfilled demand?"
# MAGIC SELECT `Customer Segment`, `Product Family`, MEASURE(`Unfulfilled Units`) AS unfulfilled
# MAGIC FROM main.intel_corp_planning_chp.mv_demand_fulfillment
# MAGIC GROUP BY ALL
# MAGIC ORDER BY unfulfilled DESC
# MAGIC LIMIT 5;
# MAGIC ```
# MAGIC
# MAGIC ```sql
# MAGIC -- Title: Fulfillment rate by customer segment
# MAGIC -- Question: "What is the demand fulfillment rate by customer segment?"
# MAGIC SELECT `Customer Segment`, MEASURE(`Fulfillment Rate Pct`) AS fulfillment_rate
# MAGIC FROM main.intel_corp_planning_chp.mv_demand_fulfillment
# MAGIC GROUP BY ALL
# MAGIC ORDER BY fulfillment_rate DESC;
# MAGIC ```
# MAGIC
# MAGIC > **Why each one matters:** Genie matches a new question against your sample queries by similarity. Whichever certified query is closest is used as a strong template — including which tables to join, which metric view to prefer, and what filter shape to use.
# MAGIC
# MAGIC When done, rerun notebook 04 with `iteration_label='v3_sample_queries'`.

# COMMAND ----------

# Print clickable URLs to make the UI step painless during the workshop.
print(f"Supply UI:  {host}/genie/rooms/{SUPPLY_SPACE_ID}")
print(f"Demand UI:  {host}/genie/rooms/{DEMAND_SPACE_ID}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## v4 — Named instructions in the Genie UI
# MAGIC
# MAGIC Instructions are *short, named rules* Genie applies on every query. They go in the Genie UI under **Instructions**. Suggested set for the Supply space:
# MAGIC
# MAGIC | Title | Content |
# MAGIC |---|---|
# MAGIC | Quarter format | Quarter values are strings like '2025Q3'. To filter a year, use `LIKE '2025%'`. Order chronologically by the string itself. |
# MAGIC | Use metric views first | For yield, capacity, or bin questions, use `mv_yield_performance` or `mv_capacity_utilization` with `MEASURE()`. Only fall back to raw `fact_yield` / `fact_capacity` for column-level detail. |
# MAGIC | Bin shares | Bin share = `bin_X_units / (bin_a + bin_b + bin_c)`. Always compute the share — never divide bin units by total die. |
# MAGIC | Front-end vs back-end | Wafer-start questions only apply to fabs where `fab_type = 'front_end'`. Back-end fabs report assembled units. |
# MAGIC | BU mapping | Use the long names from `dim_business_unit.bu_name` whenever a BU code appears in a result. |
# MAGIC
# MAGIC Demand space:
# MAGIC
# MAGIC | Title | Content |
# MAGIC |---|---|
# MAGIC | Forecast vs orders | When a user says "forecasted demand", use `fact_demand_forecast.forecast_units`. When they say "actual demand" or "orders", use `fact_orders.ordered_units`. They are NOT the same. |
# MAGIC | Fulfillment rate math | `Fulfillment Rate = SUM(fulfilled_units) / SUM(ordered_units)`, never `AVG(per-row rate)`. |
# MAGIC | Soft forecasts | `confidence < 0.7` is a soft forecast — flag it when reporting forecast totals. |
# MAGIC | Quarter format + BU mapping | (same as Supply) |
# MAGIC
# MAGIC When done, rerun notebook 04 with `iteration_label='v4_instructions'`.

# COMMAND ----------

# MAGIC %md
# MAGIC ## v5 — Knowledge Store entries (glossary)
# MAGIC
# MAGIC The **Knowledge Store** is for short business-glossary entries: terms, acronyms, and 1-line definitions Genie should know but that are too small to be sample queries or instructions.
# MAGIC
# MAGIC Open: **Catalog → Knowledge Store** in the workspace, attach to both spaces.
# MAGIC
# MAGIC Suggested entries:
# MAGIC
# MAGIC | Term | Definition |
# MAGIC |---|---|
# MAGIC | **Yield miss** | Negative yield variance — actual yield_pct is below forecast_yield_pct. |
# MAGIC | **Binning variance** | Difference between actual bin share (e.g. bin A units / total binned units) and the forecasted bin share. |
# MAGIC | **Oversubscribed** | A fab with utilization_pct > 95 — capacity loaded exceeds 95% of available wafer starts. |
# MAGIC | **Headroom** | Unused capacity = capacity_wafer_starts - loaded_wafer_starts. |
# MAGIC | **Hyperscaler** | Customer segment for cloud providers (AWS-class buyers). |
# MAGIC | **Wafer start** | The unit of front-end fab production. Each wafer typically yields hundreds of die after probe. |
# MAGIC | **Bin A / B / C** | Marketing bins for finished die: A=premium ASP, B=standard, C=value. |
# MAGIC | **CCG / DCAI / NEX / FOUNDRY / MOBILEYE** | Business unit codes — see `dim_business_unit.bu_name` for full names. |
# MAGIC
# MAGIC When done, rerun notebook 04 with `iteration_label='v5_knowledge_store'`.

# COMMAND ----------

# MAGIC %md
# MAGIC ## Compare iterations (MLflow)

# COMMAND ----------

import mlflow
exp_path = f"/Users/{w.current_user.me().user_name}/genie_workshop/benchmark"
mlflow.set_experiment(exp_path)
exp = mlflow.get_experiment_by_name(exp_path)

if exp is not None:
    runs_df = mlflow.search_runs(experiment_ids=[exp.experiment_id], order_by=["start_time ASC"])
    cols = [
        "tags.mlflow.runName",
        "metrics.sql_coverage_mean",
        "metrics.result_match_mean",
        "metrics.llm_correctness_mean",
        "metrics.p50_latency_sec",
    ]
    available = [c for c in cols if c in runs_df.columns]
    display(runs_df[available])
else:
    print("Run notebook 04 first to populate the experiment.")

# COMMAND ----------

# MAGIC %md
# MAGIC ✅ **Done.** You have a single chart that shows lift across v1 → v5 — the iteration arc the customer will follow when they ramp Genie spaces beyond the workshop.
# MAGIC
# MAGIC **Typical workshop result on this dataset:**
# MAGIC - v1: result_match ≈ 0.45, llm_correctness ≈ 0.55
# MAGIC - v2 (comments): +0.05–0.10 on result_match
# MAGIC - v3 (sample queries): +0.20 on result_match — biggest lever
# MAGIC - v4 (instructions): +0.10 on llm_correctness (cleaner narrative)
# MAGIC - v5 (knowledge store): +0.05 on rare/edge questions
# MAGIC
# MAGIC ➡️ Notebook **06** wraps both spaces in an Agent Bricks Multi-Agent Supervisor.
