# Databricks notebook source
# MAGIC %md
# MAGIC # Step 3 — Parametric SQL sample queries (the highest-leverage curation step)
# MAGIC
# MAGIC Sample queries with parameters teach Genie:
# MAGIC - the **right join graph** (which keys to use)
# MAGIC - the **right metrics** (e.g., variance = actual - forecast, not raw value)
# MAGIC - the **right filters** (e.g., "next 4 quarters" → join `dim_quarter` and use `is_future`)
# MAGIC
# MAGIC We mark each as a **Certified Verified Query** so Genie treats them as ground truth.
# MAGIC The parameters (`:bu`, `:quarter`, `:segment`) let one query answer many similar questions.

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
    # Fallback: look up by name
    r = requests.get(f"{HOST}/api/2.0/genie/spaces", headers=HEADERS,
                     params={"page_size": 100})
    for s in r.json().get("spaces", []):
        if s.get("title") == "intel-corp-planning":
            space_id = s["space_id"]; break
print("space:", space_id)

# COMMAND ----------

# MAGIC %md ## 3.1 The 6 parametric verified queries

# COMMAND ----------

CURATED_QUERIES = [
    {
        "title": "Yield variance vs forecast by product family",
        "question": "Which product families are experiencing the largest yield variance from forecast?",
        "sql": """
        SELECT product_family,
               MEASURE(yield_variance_pp) AS avg_yield_variance_pp,
               MEASURE(total_die_pass)    AS total_die_pass
        FROM   workshop.corp_planning.mv_yield
        WHERE  target_quarter >= :since_quarter
        GROUP  BY product_family
        ORDER  BY avg_yield_variance_pp ASC
        """,
        "params": [{"name": "since_quarter", "type": "STRING", "default_value": "2025Q1"}],
    },
    {
        "title": "Bin distribution variance by product family",
        "question": "Which product families have the largest bin variance from forecast?",
        "sql": """
        SELECT product_family,
               MEASURE(bin_a_variance_pp) AS bin_a_var,
               MEASURE(bin_b_variance_pp) AS bin_b_var,
               MEASURE(bin_c_variance_pp) AS bin_c_var
        FROM   workshop.corp_planning.mv_yield
        WHERE  target_quarter >= :since_quarter
        GROUP  BY product_family
        ORDER  BY bin_c_var DESC
        """,
        "params": [{"name": "since_quarter", "type": "STRING", "default_value": "2025Q1"}],
    },
    {
        "title": "Unfulfilled demand by segment and product family",
        "question": "Which customer segments and product families have the highest unfulfilled demand?",
        "sql": """
        SELECT customer_segment,
               product_family,
               MEASURE(unfulfilled_units) AS unfulfilled_units,
               MEASURE(unfulfilled_pct)   AS unfulfilled_pct
        FROM   workshop.corp_planning.mv_orders
        WHERE  target_quarter >= :since_quarter
        GROUP  BY customer_segment, product_family
        ORDER  BY unfulfilled_units DESC
        LIMIT  20
        """,
        "params": [{"name": "since_quarter", "type": "STRING", "default_value": "2025Q1"}],
    },
    {
        "title": "Forward demand signal by BU, next N quarters",
        "question": "What is the forward demand by BU for the next 4 quarters?",
        "sql": """
        WITH latest_forecast AS (
          SELECT MAX(forecast_quarter) AS fq
          FROM   workshop.corp_planning.mv_demand
        ),
        next_quarters AS (
          SELECT quarter_key
          FROM   workshop.corp_planning.dim_quarter
          WHERE  is_future = true
          ORDER  BY start_date
          LIMIT  :horizon
        )
        SELECT bu_code,
               target_quarter,
               MEASURE(forecast_units)       AS forecast_units,
               MEASURE(forecast_revenue_usd) AS forecast_revenue_usd
        FROM   workshop.corp_planning.mv_demand
        WHERE  forecast_quarter = (SELECT fq FROM latest_forecast)
          AND  target_quarter IN (SELECT quarter_key FROM next_quarters)
        GROUP  BY bu_code, target_quarter
        ORDER  BY target_quarter, forecast_units DESC
        """,
        "params": [{"name": "horizon", "type": "INT", "default_value": "4"}],
    },
    {
        "title": "Capacity loading vs forward demand by BU",
        "question": "How does capacity loading compare to forward demand by BU over the next 4 quarters?",
        "sql": """
        WITH dq AS (
          SELECT quarter_key
          FROM   workshop.corp_planning.dim_quarter
          WHERE  is_future = true
          ORDER  BY start_date
          LIMIT  :horizon
        ),
        cap AS (
          SELECT bu_code, target_quarter,
                 MEASURE(utilization_pct) AS util_pct,
                 MEASURE(capacity)        AS cap,
                 MEASURE(loaded)          AS loaded
          FROM   workshop.corp_planning.mv_capacity
          WHERE  target_quarter IN (SELECT quarter_key FROM dq)
          GROUP  BY bu_code, target_quarter
        ),
        dem AS (
          SELECT bu_code, target_quarter,
                 MEASURE(forecast_units)        AS forecast_units
          FROM   workshop.corp_planning.mv_demand
          WHERE  target_quarter IN (SELECT quarter_key FROM dq)
          GROUP  BY bu_code, target_quarter
        )
        SELECT cap.bu_code, cap.target_quarter,
               cap.util_pct, cap.cap, cap.loaded, dem.forecast_units
        FROM   cap LEFT JOIN dem USING (bu_code, target_quarter)
        ORDER  BY target_quarter, util_pct DESC
        """,
        "params": [{"name": "horizon", "type": "INT", "default_value": "4"}],
    },
    {
        "title": "Top customers with unfulfilled demand for a BU",
        "question": "Which customers have the most unfulfilled demand for :bu?",
        "sql": """
        SELECT c.customer_name, c.customer_segment, c.region,
               SUM(o.ordered_units - o.fulfilled_units) AS unfulfilled_units,
               SUM(o.revenue_usd)                       AS revenue_usd
        FROM   workshop.corp_planning.fact_orders o
        JOIN   workshop.corp_planning.dim_customer c USING (customer_id)
        JOIN   workshop.corp_planning.dim_product  p USING (product_id)
        WHERE  p.bu_code = :bu
          AND  o.target_quarter >= :since_quarter
        GROUP  BY c.customer_name, c.customer_segment, c.region
        HAVING SUM(o.ordered_units - o.fulfilled_units) > 0
        ORDER  BY unfulfilled_units DESC
        LIMIT  20
        """,
        "params": [
            {"name": "bu",            "type": "STRING", "default_value": "DCAI"},
            {"name": "since_quarter", "type": "STRING", "default_value": "2025Q1"},
        ],
    },
]

# COMMAND ----------

# MAGIC %md ## 3.2 Push them into the Genie space as Verified Queries

# COMMAND ----------

# As of writing, certified-query CRUD is via /api/2.0/genie/spaces/{id}/queries.
# We re-create them idempotently (delete-then-create on title match).

def list_curated(space_id):
    r = requests.get(f"{HOST}/api/2.0/genie/spaces/{space_id}/queries",
                     headers=HEADERS, params={"page_size": 200})
    r.raise_for_status()
    return r.json().get("queries", [])

def delete_curated(space_id, query_id):
    requests.delete(f"{HOST}/api/2.0/genie/spaces/{space_id}/queries/{query_id}",
                    headers=HEADERS)

def upsert_curated(space_id, q):
    existing = list_curated(space_id)
    for e in existing:
        if e.get("title") == q["title"]:
            delete_curated(space_id, e["query_id"])
    body = {
        "title": q["title"],
        "question": q["question"],
        "query": q["sql"].strip(),
        "parameters": q.get("params", []),
        "is_certified": True,
    }
    r = requests.post(f"{HOST}/api/2.0/genie/spaces/{space_id}/queries",
                      headers=HEADERS, data=json.dumps(body))
    r.raise_for_status()
    return r.json()

for q in CURATED_QUERIES:
    out = upsert_curated(space_id, q)
    print(f"  certified: {q['title']}  -> {out.get('query_id', 'OK')}")

# COMMAND ----------

# MAGIC %md
# MAGIC ### Talk-track callouts after this step
# MAGIC
# MAGIC Re-run the 3 anchor questions (notebook 01) and watch:
# MAGIC - Genie now picks the right metric view by default
# MAGIC - The "yield variance" question returns *signed* variance, not raw yield
# MAGIC - The "next 4 quarters" question correctly filters via `is_future`
# MAGIC
# MAGIC This is the single biggest accuracy lever. Every Intel team should own a
# MAGIC version-controlled set of certified queries per Genie space.
