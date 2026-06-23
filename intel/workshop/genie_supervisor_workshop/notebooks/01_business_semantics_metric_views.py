# Databricks notebook source
# MAGIC %md
# MAGIC # 01 — Business Semantics: Metric Views + COMMENTs
# MAGIC
# MAGIC **Goal:** Build the **semantic layer** that Genie reads. Two things move accuracy more than anything else:
# MAGIC 1. **Tight column COMMENTs** on the underlying tables.
# MAGIC 2. **UC Metric Views** that name the business KPIs (yield variance, fulfillment rate, capacity utilization) so Genie doesn't have to re-derive them.
# MAGIC
# MAGIC **Reference:**
# MAGIC - [Business semantics overview](https://docs.databricks.com/aws/en/business-semantics/)
# MAGIC - [Metric Views syntax](https://docs.databricks.com/aws/en/metric-views/data-modeling/syntax)
# MAGIC - [Genie best practices — start with the schema](https://docs.databricks.com/aws/en/genie/best-practices)
# MAGIC
# MAGIC **Output of this notebook:**
# MAGIC - 3 metric views in the bound corp-planning schema (default `main.intel_corp_planning_chp`):
# MAGIC   - `mv_yield_performance` — yield/binning vs forecast (Supply space)
# MAGIC   - `mv_capacity_utilization` — capacity vs loaded (Supply space)
# MAGIC   - `mv_demand_fulfillment` — orders / forecast / fulfillment / revenue (Demand space)
# MAGIC - Reinforced table + column COMMENTs across all 10 tables.

# COMMAND ----------

dbutils.widgets.text("catalog", "main")
dbutils.widgets.text("schema", "intel_corp_planning_chp")
dbutils.widgets.text("warehouse_id", "")

CATALOG = dbutils.widgets.get("catalog")
SCHEMA = dbutils.widgets.get("schema")
SCHEMA_FQ = f"{CATALOG}.{SCHEMA}"
print(f"Working in {SCHEMA_FQ}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. Reinforce table + column COMMENTs
# MAGIC
# MAGIC The data was created with comments already, but in real customer engagements the schemas often arrive bare. Run these as the first move every time — Genie reads them and they are a 1:1 quality lever.

# COMMAND ----------

# Idempotent: re-running just refreshes the comments.
COMMENTS = [
    # ---- table-level ----
    f"COMMENT ON TABLE {SCHEMA_FQ}.fact_yield IS 'Yield + bin distribution per lot, with the forecast values for that lot. Compute yield/binning variance vs forecast from this table.'",
    f"COMMENT ON TABLE {SCHEMA_FQ}.fact_capacity IS 'Capacity available and loaded by BU/fab/quarter. utilization_pct > 95 means the fab is oversubscribed.'",
    f"COMMENT ON TABLE {SCHEMA_FQ}.fact_supply_plan IS 'Planned supply by product/fab/quarter. Front-end fabs report wafer starts; back-end fabs report assembled units.'",
    f"COMMENT ON TABLE {SCHEMA_FQ}.fact_demand_forecast IS 'Rolling demand forecast. Each row = a forecast made in forecast_quarter for delivery in target_quarter.'",
    f"COMMENT ON TABLE {SCHEMA_FQ}.fact_orders IS 'Customer purchase orders. fulfilled_units < ordered_units indicates unfulfilled demand.'",

    # ---- column-level on fact_yield (most queried) ----
    f"COMMENT ON COLUMN {SCHEMA_FQ}.fact_yield.yield_pct IS 'Actual yield % for the lot (die_pass / (die_pass + die_fail) * 100). Higher is better.'",
    f"COMMENT ON COLUMN {SCHEMA_FQ}.fact_yield.forecast_yield_pct IS 'Forecasted yield % for the lot. Variance from yield_pct is the yield miss.'",
    f"COMMENT ON COLUMN {SCHEMA_FQ}.fact_yield.bin_a_units IS 'Premium-bin units (Bin A). Highest ASP. Compare to forecast_bin_a_share for binning variance.'",
    f"COMMENT ON COLUMN {SCHEMA_FQ}.fact_yield.bin_b_units IS 'Standard-bin units (Bin B).'",
    f"COMMENT ON COLUMN {SCHEMA_FQ}.fact_yield.bin_c_units IS 'Value-bin units (Bin C). Lowest ASP.'",

    # ---- column-level on fact_capacity ----
    f"COMMENT ON COLUMN {SCHEMA_FQ}.fact_capacity.utilization_pct IS 'loaded / capacity * 100. >95 = oversubscribed; <60 = underutilized headroom.'",
    f"COMMENT ON COLUMN {SCHEMA_FQ}.fact_capacity.capacity_wafer_starts IS 'Total available wafer starts in the quarter.'",
    f"COMMENT ON COLUMN {SCHEMA_FQ}.fact_capacity.loaded_wafer_starts IS 'Wafer starts already planned for use. Subtract from capacity for headroom.'",

    # ---- column-level on fact_orders ----
    f"COMMENT ON COLUMN {SCHEMA_FQ}.fact_orders.ordered_units IS 'Customer-requested units on the order.'",
    f"COMMENT ON COLUMN {SCHEMA_FQ}.fact_orders.fulfilled_units IS 'Units actually shipped. Always <= ordered_units. ordered - fulfilled = unfulfilled demand.'",
    f"COMMENT ON COLUMN {SCHEMA_FQ}.fact_orders.revenue_usd IS 'Revenue from fulfilled units only (not committed but unfulfilled).'",

    # ---- column-level on fact_demand_forecast ----
    f"COMMENT ON COLUMN {SCHEMA_FQ}.fact_demand_forecast.forecast_quarter IS 'Quarter when the forecast was made. Different from target_quarter (delivery).'",
    f"COMMENT ON COLUMN {SCHEMA_FQ}.fact_demand_forecast.target_quarter IS 'Quarter the forecast is for (delivery). Use this to compare forecast vs actual orders.'",
    f"COMMENT ON COLUMN {SCHEMA_FQ}.fact_demand_forecast.confidence IS 'Forecaster confidence 0.0-1.0. <0.7 = soft forecast.'",

    # ---- dim COMMENTs (smaller but high-leverage for Genie) ----
    f"COMMENT ON COLUMN {SCHEMA_FQ}.dim_customer.customer_segment IS 'Customer segment. Values: Hyperscaler, OEM, Auto OEM, Channel, Government.'",
    f"COMMENT ON COLUMN {SCHEMA_FQ}.dim_customer.region IS 'Region. Values: NA, EMEA, APAC, China.'",
    f"COMMENT ON COLUMN {SCHEMA_FQ}.dim_product.product_family IS 'Product family, e.g. Core Ultra, Xeon 6, Gaudi 3, EyeQ7.'",
    f"COMMENT ON COLUMN {SCHEMA_FQ}.dim_product.target_bin IS 'Marketing bin target. A=premium, B=standard, C=value.'",
    f"COMMENT ON COLUMN {SCHEMA_FQ}.dim_business_unit.bu_code IS 'Short BU code. Values: CCG, DCAI, NEX, FOUNDRY, MOBILEYE — see dim_business_unit.bu_name for the long form.'",
    f"COMMENT ON COLUMN {SCHEMA_FQ}.dim_fab.fab_type IS 'Fab type. front_end = wafer fab; back_end = assembly/test only (no wafer starts).'",
]

for c in COMMENTS:
    spark.sql(c)
print(f"Applied {len(COMMENTS)} COMMENT statements.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Why metric views (not just plain views)
# MAGIC
# MAGIC | Plain view | UC Metric View |
# MAGIC |---|---|
# MAGIC | Aggregation locked at create time | Flexible at query time |
# MAGIC | `SUM(revenue) / SUM(units)` re-aggregated incorrectly when grouped | `MEASURE()` re-aggregates safely |
# MAGIC | Joins must be repeated everywhere | Joins declared once in YAML |
# MAGIC | Genie sees columns, has to guess the metric | Genie sees `Yield Variance %` as a named, governed measure |
# MAGIC
# MAGIC Each measure becomes a first-class **business term** in Genie. When a user asks *"what's the yield variance?"*, Genie hits the metric view and gets the canonical definition every time.

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. Metric View 1 — Yield performance (Supply space)

# COMMAND ----------

# BU name resolution as a CASE expr — avoids a second-level join through dim_product.
# (Cleaner for metric views than nested joins on a small, fixed enum like BU.)
BU_CASE = """CASE p.bu_code
        WHEN 'CCG' THEN 'Client Computing Group'
        WHEN 'DCAI' THEN 'Data Center & AI'
        WHEN 'NEX' THEN 'Network & Edge'
        WHEN 'FOUNDRY' THEN 'Intel Foundry'
        WHEN 'MOBILEYE' THEN 'Mobileye'
        ELSE 'Unknown' END"""

spark.sql(f"""
CREATE OR REPLACE VIEW {SCHEMA_FQ}.mv_yield_performance
WITH METRICS
LANGUAGE YAML
AS $$
version: 1.1
comment: "Yield and bin performance per product / fab / BU / quarter. Joined to product and fab dims."
source: {SCHEMA_FQ}.fact_yield
joins:
  - name: p
    source: {SCHEMA_FQ}.dim_product
    using: [product_id]
  - name: f
    source: {SCHEMA_FQ}.dim_fab
    using: [fab_id]
dimensions:
  - name: Product Family
    expr: p.product_family
    comment: "Product family, e.g. Core Ultra, Xeon 6."
  - name: SKU
    expr: p.sku
  - name: Target Bin
    expr: p.target_bin
    comment: "Marketing target bin: A premium, B standard, C value."
  - name: BU Code
    expr: p.bu_code
  - name: BU Name
    expr: {BU_CASE}
  - name: Fab Name
    expr: f.fab_name
  - name: Fab Location
    expr: f.location
  - name: Fab Type
    expr: f.fab_type
  - name: Target Quarter
    expr: target_quarter
  - name: Year
    expr: LEFT(target_quarter, 4)
  - name: Lot Close Date
    expr: lot_close_date
measures:
  - name: Avg Actual Yield Pct
    expr: AVG(yield_pct)
    comment: "Actual yield %, averaged across lots."
  - name: Avg Forecast Yield Pct
    expr: AVG(forecast_yield_pct)
  - name: Yield Variance Pct
    expr: AVG(yield_pct - forecast_yield_pct)
    comment: "Actual minus forecast. Negative means we missed forecast."
  - name: Total Wafers In
    expr: SUM(wafers_in)
  - name: Total Die Pass
    expr: SUM(die_pass)
  - name: Total Die Fail
    expr: SUM(die_fail)
  - name: Total Bin A Units
    expr: SUM(bin_a_units)
  - name: Total Bin B Units
    expr: SUM(bin_b_units)
  - name: Total Bin C Units
    expr: SUM(bin_c_units)
  - name: Actual Bin A Share Pct
    expr: SUM(bin_a_units) * 100.0 / NULLIF(SUM(bin_a_units + bin_b_units + bin_c_units), 0)
    comment: "Share of bin A in total binned units. Compare to Avg Forecast Bin A Share Pct."
  - name: Avg Forecast Bin A Share Pct
    expr: AVG(forecast_bin_a_share)
  - name: Lot Count
    expr: COUNT(DISTINCT lot_id)
$$
""")
print(f"Created {SCHEMA_FQ}.mv_yield_performance")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. Metric View 2 — Capacity utilization (Supply space)

# COMMAND ----------

spark.sql(f"""
CREATE OR REPLACE VIEW {SCHEMA_FQ}.mv_capacity_utilization
WITH METRICS
LANGUAGE YAML
AS $$
version: 1.1
comment: "Capacity vs loaded wafer starts by BU / fab / quarter. >95% utilization = oversubscribed."
source: {SCHEMA_FQ}.fact_capacity
joins:
  - name: f
    source: {SCHEMA_FQ}.dim_fab
    using: [fab_id]
  - name: bu
    source: {SCHEMA_FQ}.dim_business_unit
    using: [bu_code]
dimensions:
  - name: BU Code
    expr: bu_code
  - name: BU Name
    expr: bu.bu_name
  - name: Fab Name
    expr: f.fab_name
  - name: Fab Location
    expr: f.location
  - name: Fab Type
    expr: f.fab_type
  - name: Target Quarter
    expr: target_quarter
  - name: Year
    expr: LEFT(target_quarter, 4)
measures:
  - name: Total Capacity Wafer Starts
    expr: SUM(capacity_wafer_starts)
  - name: Total Loaded Wafer Starts
    expr: SUM(loaded_wafer_starts)
  - name: Avg Utilization Pct
    expr: AVG(utilization_pct)
    comment: "Average utilization across the grain. >95 oversubscribed, <60 underutilized."
  - name: Unused Wafer Starts
    expr: SUM(capacity_wafer_starts - loaded_wafer_starts)
    comment: "Headroom: capacity left unused at this grain."
  - name: Oversubscribed Cells
    expr: SUM(CASE WHEN utilization_pct > 95 THEN 1 ELSE 0 END)
    comment: "Count of (BU, fab, quarter) cells running hot."
$$
""")
print(f"Created {SCHEMA_FQ}.mv_capacity_utilization")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. Metric View 3 — Demand fulfillment (Demand space)

# COMMAND ----------

spark.sql(f"""
CREATE OR REPLACE VIEW {SCHEMA_FQ}.mv_demand_fulfillment
WITH METRICS
LANGUAGE YAML
AS $$
version: 1.1
comment: "Orders, fulfillment, revenue, and unfulfilled demand by customer / product / quarter."
source: {SCHEMA_FQ}.fact_orders
joins:
  - name: c
    source: {SCHEMA_FQ}.dim_customer
    using: [customer_id]
  - name: p
    source: {SCHEMA_FQ}.dim_product
    using: [product_id]
dimensions:
  - name: Customer Name
    expr: c.customer_name
  - name: Customer Segment
    expr: c.customer_segment
    comment: "Hyperscaler, OEM, Auto OEM, Channel, Government."
  - name: Region
    expr: c.region
  - name: Product Family
    expr: p.product_family
  - name: SKU
    expr: p.sku
  - name: BU Code
    expr: p.bu_code
  - name: BU Name
    expr: {BU_CASE}
  - name: Target Quarter
    expr: target_quarter
  - name: Year
    expr: LEFT(target_quarter, 4)
  - name: Order Date
    expr: order_date
measures:
  - name: Total Ordered Units
    expr: SUM(ordered_units)
  - name: Total Fulfilled Units
    expr: SUM(fulfilled_units)
  - name: Unfulfilled Units
    expr: SUM(ordered_units - fulfilled_units)
    comment: "Customer demand we did not ship. The headline shortage metric."
  - name: Fulfillment Rate Pct
    expr: SUM(fulfilled_units) * 100.0 / NULLIF(SUM(ordered_units), 0)
    comment: "Safely re-aggregates: do not compute as AVG(per-row rate)."
  - name: Total Revenue Usd
    expr: SUM(revenue_usd)
  - name: Order Count
    expr: COUNT(DISTINCT order_id)
  - name: Customer Count
    expr: COUNT(DISTINCT customer_id)
$$
""")
print(f"Created {SCHEMA_FQ}.mv_demand_fulfillment")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 6. Smoke test the metric views
# MAGIC
# MAGIC Three queries — one per view — to verify they compile and return sane numbers. These are the same kinds of queries Genie will issue.

# COMMAND ----------

display(spark.sql(f"""
SELECT
  `Product Family`,
  MEASURE(`Avg Actual Yield Pct`)   AS avg_actual,
  MEASURE(`Avg Forecast Yield Pct`) AS avg_forecast,
  MEASURE(`Yield Variance Pct`)     AS variance
FROM {SCHEMA_FQ}.mv_yield_performance
GROUP BY ALL
ORDER BY variance ASC
LIMIT 10
"""))

# COMMAND ----------

display(spark.sql(f"""
SELECT
  `BU Name`,
  `Target Quarter`,
  MEASURE(`Avg Utilization Pct`)        AS utilization,
  MEASURE(`Oversubscribed Cells`)       AS oversubscribed_cells,
  MEASURE(`Unused Wafer Starts`)        AS unused
FROM {SCHEMA_FQ}.mv_capacity_utilization
WHERE `Target Quarter` LIKE '2025%'
GROUP BY ALL
ORDER BY `BU Name`, `Target Quarter`
"""))

# COMMAND ----------

display(spark.sql(f"""
SELECT
  `Customer Segment`,
  MEASURE(`Total Ordered Units`)      AS ordered,
  MEASURE(`Total Fulfilled Units`)    AS fulfilled,
  MEASURE(`Unfulfilled Units`)        AS unfulfilled,
  MEASURE(`Fulfillment Rate Pct`)     AS fulfillment_rate,
  MEASURE(`Total Revenue Usd`)        AS revenue
FROM {SCHEMA_FQ}.mv_demand_fulfillment
GROUP BY ALL
ORDER BY unfulfilled DESC
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 7. Pass metric view names downstream

# COMMAND ----------

SUPPLY_METRIC_VIEWS = [f"{SCHEMA_FQ}.mv_yield_performance", f"{SCHEMA_FQ}.mv_capacity_utilization"]
DEMAND_METRIC_VIEWS = [f"{SCHEMA_FQ}.mv_demand_fulfillment"]

dbutils.jobs.taskValues.set(key="supply_metric_views", value=SUPPLY_METRIC_VIEWS)
dbutils.jobs.taskValues.set(key="demand_metric_views", value=DEMAND_METRIC_VIEWS)

print("Supply metric views:", SUPPLY_METRIC_VIEWS)
print("Demand metric views:", DEMAND_METRIC_VIEWS)

# COMMAND ----------

# MAGIC %md
# MAGIC ✅ **Done.** Genie now has both the **column-level grammar** (COMMENTs) and the **business-term grammar** (metric views).
# MAGIC
# MAGIC Next: notebook **02** creates the Supply Genie space and seeds it with these tables, metric views, sample queries, and instructions.
