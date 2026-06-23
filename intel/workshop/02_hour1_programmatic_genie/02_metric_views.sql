-- Step 2 — Build the semantic layer with UC Metric Views
--
-- Why this matters (talk track):
--   The "what is our run-rate ARR?" problem from the UC Semantics deck shows up
--   at Intel as: "what is our unfulfilled demand?" — five analysts, five answers.
--   Metric views make the definition canonical, governed, and reusable across
--   Genie, dashboards, and SQL clients.
--
-- We define ONE metric view per fact table, with the measures and dimensions
-- that map to the 3 anchor benchmark questions:
--   Q1 yield variance     -> mv_yield
--   Q2 unfulfilled demand -> mv_orders
--   Q3 demand + capacity  -> mv_demand + mv_capacity

USE CATALOG workshop;
USE SCHEMA  corp_planning;

-- =====================================================================
-- mv_orders : revenue, units ordered/fulfilled, unfulfilled units + pct
-- =====================================================================
CREATE OR REPLACE VIEW v_orders_enriched AS
SELECT o.*,
       p.product_family, p.bu_code, p.target_bin AS product_target_bin,
       c.customer_segment, c.region
FROM   fact_orders o
JOIN   dim_product  p USING (product_id)
JOIN   dim_customer c USING (customer_id);

CREATE OR REPLACE METRIC VIEW mv_orders
WITH METRICS (
    -- DIMENSIONS
    DIMENSION target_quarter    AS target_quarter,
    DIMENSION order_status      AS order_status,
    DIMENSION product_family    AS product_family,
    DIMENSION bu_code           AS bu_code,
    DIMENSION customer_segment  AS customer_segment,
    DIMENSION region            AS region,

    -- MEASURES
    MEASURE revenue_usd         AS SUM(revenue_usd),
    MEASURE ordered_units       AS SUM(ordered_units),
    MEASURE fulfilled_units     AS SUM(fulfilled_units),
    MEASURE unfulfilled_units   AS SUM(ordered_units - fulfilled_units),
    MEASURE unfulfilled_pct     AS 100.0 * SUM(ordered_units - fulfilled_units)
                                    / NULLIF(SUM(ordered_units), 0)
)
AS SELECT * FROM v_orders_enriched;

COMMENT ON VIEW mv_orders IS
  'Canonical orders metric view. Use MEASURE(unfulfilled_units) for the unfulfilled-demand benchmark question; do NOT roll your own.';

-- =====================================================================
-- mv_yield : yield variance (actual - forecast), bin variance
-- =====================================================================
CREATE OR REPLACE VIEW v_yield_enriched AS
SELECT y.*,
       p.product_family, p.bu_code, p.target_bin AS product_target_bin,
       (y.yield_pct - y.forecast_yield_pct)                       AS yield_variance_pp,
       (100.0 * y.bin_a_units / NULLIF(y.die_pass, 0)
            - y.forecast_bin_a_share)                             AS bin_a_variance_pp,
       (100.0 * y.bin_b_units / NULLIF(y.die_pass, 0)
            - y.forecast_bin_b_share)                             AS bin_b_variance_pp,
       (100.0 * y.bin_c_units / NULLIF(y.die_pass, 0)
            - y.forecast_bin_c_share)                             AS bin_c_variance_pp
FROM   fact_yield y
JOIN   dim_product p USING (product_id);

CREATE OR REPLACE METRIC VIEW mv_yield
WITH METRICS (
    DIMENSION target_quarter      AS target_quarter,
    DIMENSION product_family      AS product_family,
    DIMENSION bu_code             AS bu_code,
    DIMENSION fab_id              AS fab_id,

    MEASURE yield_pct             AS AVG(yield_pct),
    MEASURE forecast_yield_pct    AS AVG(forecast_yield_pct),
    MEASURE yield_variance_pp     AS AVG(yield_variance_pp),
    MEASURE bin_a_variance_pp     AS AVG(bin_a_variance_pp),
    MEASURE bin_b_variance_pp     AS AVG(bin_b_variance_pp),
    MEASURE bin_c_variance_pp     AS AVG(bin_c_variance_pp),
    MEASURE total_die_pass        AS SUM(die_pass)
)
AS SELECT * FROM v_yield_enriched;

COMMENT ON VIEW mv_yield IS
  'Yield + bin variance vs forecast. yield_variance_pp is signed (negative = underperforming forecast). Use this for any "yield/bin variance from forecast" question.';

-- =====================================================================
-- mv_demand : forecast units / revenue, with horizon dimension
-- =====================================================================
CREATE OR REPLACE VIEW v_demand_enriched AS
SELECT d.*,
       p.product_family, p.bu_code,
       c.customer_segment, c.region
FROM   fact_demand_forecast d
JOIN   dim_product  p USING (product_id)
JOIN   dim_customer c USING (customer_id);

CREATE OR REPLACE METRIC VIEW mv_demand
WITH METRICS (
    DIMENSION forecast_quarter    AS forecast_quarter,
    DIMENSION target_quarter      AS target_quarter,
    DIMENSION product_family      AS product_family,
    DIMENSION bu_code             AS bu_code,
    DIMENSION customer_segment    AS customer_segment,
    DIMENSION region              AS region,

    MEASURE forecast_units        AS SUM(forecast_units),
    MEASURE forecast_revenue_usd  AS SUM(forecast_revenue_usd),
    MEASURE avg_confidence        AS AVG(confidence)
)
AS SELECT * FROM v_demand_enriched;

COMMENT ON VIEW mv_demand IS
  'Demand forecast metric view. Filter by forecast_quarter = latest available and target_quarter IN next-4-quarters to get the forward demand signal.';

-- =====================================================================
-- mv_capacity : utilization, headroom
-- =====================================================================
CREATE OR REPLACE METRIC VIEW mv_capacity
WITH METRICS (
    DIMENSION target_quarter      AS target_quarter,
    DIMENSION bu_code             AS bu_code,
    DIMENSION fab_id              AS fab_id,

    MEASURE capacity              AS SUM(capacity_wafer_starts),
    MEASURE loaded                AS SUM(loaded_wafer_starts),
    MEASURE headroom              AS SUM(capacity_wafer_starts - loaded_wafer_starts),
    MEASURE utilization_pct       AS 100.0 * SUM(loaded_wafer_starts)
                                       / NULLIF(SUM(capacity_wafer_starts), 0)
)
AS SELECT * FROM fact_capacity;

COMMENT ON VIEW mv_capacity IS
  'Fab capacity utilization. utilization_pct > 95 indicates the BU is oversubscribed in that quarter.';

-- =====================================================================
-- Quick sanity check: ask the same question 4 ways and get the same number
-- =====================================================================
SELECT 'mv_orders unfulfilled by segment'  AS check_name;
SELECT customer_segment, MEASURE(unfulfilled_units) AS unfulfilled_units
FROM mv_orders
GROUP BY customer_segment
ORDER BY unfulfilled_units DESC;

SELECT 'mv_yield variance by family' AS check_name;
SELECT product_family, MEASURE(yield_variance_pp) AS variance_pp
FROM mv_yield
GROUP BY product_family
ORDER BY variance_pp ASC;

SELECT 'mv_capacity util next quarter' AS check_name;
SELECT bu_code, MEASURE(utilization_pct) AS util
FROM mv_capacity
WHERE target_quarter = '2026Q3'
GROUP BY bu_code
ORDER BY util DESC;
