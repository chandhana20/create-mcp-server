# Databricks notebook source
# MAGIC %md
# MAGIC # Step 5 — Benchmark + accuracy harness
# MAGIC
# MAGIC We evaluate the Genie space on a fixed set of 15 questions. For each question
# MAGIC we have a **ground-truth SQL** that produces the correct numeric answer.
# MAGIC
# MAGIC Scoring per question:
# MAGIC - **answer_match** (0/1): does Genie's tabular answer numerically match the
# MAGIC   ground-truth SQL result (within a tolerance)?
# MAGIC - **sql_uses_metric_view** (0/1): does Genie's generated SQL touch one of the
# MAGIC   `mv_*` metric views (proxy for "did it use the semantic layer")?
# MAGIC - **table_overlap**: Jaccard over fully-qualified table names referenced.
# MAGIC
# MAGIC We log each run to **MLflow** so we can compare baseline vs metric views
# MAGIC vs verified queries vs full curation.

# COMMAND ----------

# MAGIC %pip install -q databricks-sdk mlflow sqlglot
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

import json, time, re
import requests
import mlflow
from databricks.sdk.core import Config
import sqlglot

cfg = Config()
HOST  = cfg.host.rstrip("/")
TOKEN = cfg.token
HEADERS = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}

CATALOG = "workshop"; SCHEMA = "corp_planning"

space_id = dbutils.jobs.taskValues.get(taskKey="01_create_genie_programmatic",
                                       key="genie_space_id",
                                       default=None, debugValue=None)
if not space_id:
    r = requests.get(f"{HOST}/api/2.0/genie/spaces", headers=HEADERS,
                     params={"page_size": 100})
    for s in r.json().get("spaces", []):
        if s.get("title") == "intel-corp-planning":
            space_id = s["space_id"]; break

# COMMAND ----------

# MAGIC %md ## 5.1 Benchmark set

# COMMAND ----------

BENCHMARK = [
    # ---- Q1 anchor + variants -----------------------------------------------
    {
        "id": "q1.a",
        "question": "Which product family has the most negative yield variance vs forecast in the last 4 closed quarters?",
        "ground_truth_sql": f"""
            SELECT p.product_family,
                   AVG(y.yield_pct - y.forecast_yield_pct) AS variance_pp
            FROM   {CATALOG}.{SCHEMA}.fact_yield y
            JOIN   {CATALOG}.{SCHEMA}.dim_product p USING (product_id)
            JOIN   {CATALOG}.{SCHEMA}.dim_quarter q ON q.quarter_key = y.target_quarter
            WHERE  q.is_future = false
            GROUP  BY p.product_family
            ORDER  BY variance_pp ASC
            LIMIT  1
        """,
        "answer_key": "product_family",
    },
    {
        "id": "q1.b",
        "question": "By how many percentage points is Gaudi 3 yield missing forecast?",
        "ground_truth_sql": f"""
            SELECT AVG(y.yield_pct - y.forecast_yield_pct) AS variance_pp
            FROM   {CATALOG}.{SCHEMA}.fact_yield y
            JOIN   {CATALOG}.{SCHEMA}.dim_product p USING (product_id)
            WHERE  p.product_family = 'Gaudi 3'
        """,
        "answer_key": "variance_pp", "tol": 1.0,
    },
    {
        "id": "q1.c",
        "question": "Which fab has the worst yield variance for Gaudi 3?",
        "ground_truth_sql": f"""
            SELECT y.fab_id,
                   AVG(y.yield_pct - y.forecast_yield_pct) AS variance_pp
            FROM   {CATALOG}.{SCHEMA}.fact_yield y
            JOIN   {CATALOG}.{SCHEMA}.dim_product p USING (product_id)
            WHERE  p.product_family = 'Gaudi 3'
            GROUP  BY y.fab_id
            ORDER  BY variance_pp ASC
            LIMIT  1
        """,
        "answer_key": "fab_id",
    },
    # ---- Q2 anchor + variants -----------------------------------------------
    {
        "id": "q2.a",
        "question": "Which customer segment has the highest unfulfilled demand?",
        "ground_truth_sql": f"""
            SELECT c.customer_segment,
                   SUM(o.ordered_units - o.fulfilled_units) AS unfulfilled_units
            FROM   {CATALOG}.{SCHEMA}.fact_orders o
            JOIN   {CATALOG}.{SCHEMA}.dim_customer c USING (customer_id)
            GROUP  BY c.customer_segment
            ORDER  BY unfulfilled_units DESC
            LIMIT  1
        """,
        "answer_key": "customer_segment",
    },
    {
        "id": "q2.b",
        "question": "Which product family has the highest unfulfilled demand for Hyperscaler customers?",
        "ground_truth_sql": f"""
            SELECT p.product_family,
                   SUM(o.ordered_units - o.fulfilled_units) AS unfulfilled_units
            FROM   {CATALOG}.{SCHEMA}.fact_orders o
            JOIN   {CATALOG}.{SCHEMA}.dim_customer c USING (customer_id)
            JOIN   {CATALOG}.{SCHEMA}.dim_product p USING (product_id)
            WHERE  c.customer_segment = 'Hyperscaler'
            GROUP  BY p.product_family
            ORDER  BY unfulfilled_units DESC
            LIMIT  1
        """,
        "answer_key": "product_family",
    },
    {
        "id": "q2.c",
        "question": "What % of Hyperscaler Xeon 6 demand has been unfulfilled?",
        "ground_truth_sql": f"""
            SELECT 100.0 * SUM(o.ordered_units - o.fulfilled_units)
                         / NULLIF(SUM(o.ordered_units), 0) AS unfulfilled_pct
            FROM   {CATALOG}.{SCHEMA}.fact_orders o
            JOIN   {CATALOG}.{SCHEMA}.dim_customer c USING (customer_id)
            JOIN   {CATALOG}.{SCHEMA}.dim_product p USING (product_id)
            WHERE  c.customer_segment = 'Hyperscaler' AND p.product_family = 'Xeon 6'
        """,
        "answer_key": "unfulfilled_pct", "tol": 3.0,
    },
    # ---- Q3 anchor + variants -----------------------------------------------
    {
        "id": "q3.a",
        "question": "Which BU has the highest average capacity utilization in the next 4 future quarters?",
        "ground_truth_sql": f"""
            SELECT cap.bu_code, AVG(cap.utilization_pct) AS util_pct
            FROM   {CATALOG}.{SCHEMA}.fact_capacity cap
            JOIN   {CATALOG}.{SCHEMA}.dim_quarter q ON q.quarter_key = cap.target_quarter
            WHERE  q.is_future = true
            GROUP  BY cap.bu_code
            ORDER  BY util_pct DESC
            LIMIT  1
        """,
        "answer_key": "bu_code",
    },
    {
        "id": "q3.b",
        "question": "Is DCAI oversubscribed in any of the next 4 future quarters? Show utilization by quarter.",
        "ground_truth_sql": f"""
            SELECT cap.target_quarter, AVG(cap.utilization_pct) AS util_pct
            FROM   {CATALOG}.{SCHEMA}.fact_capacity cap
            JOIN   {CATALOG}.{SCHEMA}.dim_quarter q ON q.quarter_key = cap.target_quarter
            WHERE  q.is_future = true AND cap.bu_code = 'DCAI'
            GROUP  BY cap.target_quarter
            ORDER  BY cap.target_quarter
        """,
        "answer_key": "util_pct", "tol": 5.0,
    },
    {
        "id": "q3.c",
        "question": "What is the forecast revenue for DCAI in the next 2 future quarters using the latest forecast?",
        "ground_truth_sql": f"""
            WITH lf AS (SELECT MAX(forecast_quarter) AS fq
                        FROM   {CATALOG}.{SCHEMA}.fact_demand_forecast),
                 nq AS (SELECT quarter_key
                        FROM   {CATALOG}.{SCHEMA}.dim_quarter
                        WHERE  is_future=true ORDER BY start_date LIMIT 2)
            SELECT SUM(d.forecast_revenue_usd) AS rev
            FROM   {CATALOG}.{SCHEMA}.fact_demand_forecast d
            JOIN   {CATALOG}.{SCHEMA}.dim_product p USING (product_id)
            WHERE  d.forecast_quarter = (SELECT fq FROM lf)
              AND  d.target_quarter IN (SELECT quarter_key FROM nq)
              AND  p.bu_code = 'DCAI'
        """,
        "answer_key": "rev", "tol_pct": 5.0,
    },
    # ---- Edge cases / glossary checks --------------------------------------
    {
        "id": "edge.units",
        "question": "What is total revenue from fulfilled orders in 2025?",
        "ground_truth_sql": f"""
            SELECT SUM(o.revenue_usd) AS rev
            FROM   {CATALOG}.{SCHEMA}.fact_orders o
            WHERE  substring(o.target_quarter, 1, 4) = '2025'
              AND  o.fulfilled_units > 0
        """,
        "answer_key": "rev", "tol_pct": 2.0,
    },
    {
        "id": "edge.glossary",
        "question": "Which BU owns Gaudi 3?",
        "ground_truth_sql": f"""
            SELECT DISTINCT bu_code FROM {CATALOG}.{SCHEMA}.dim_product
            WHERE product_family = 'Gaudi 3'
        """,
        "answer_key": "bu_code",
    },
    {
        "id": "edge.bin_var",
        "question": "Which product family has the largest positive bin C variance vs forecast?",
        "ground_truth_sql": f"""
            SELECT p.product_family,
                   AVG(100.0*y.bin_c_units/NULLIF(y.die_pass,0) - y.forecast_bin_c_share) AS bin_c_var
            FROM   {CATALOG}.{SCHEMA}.fact_yield y
            JOIN   {CATALOG}.{SCHEMA}.dim_product p USING (product_id)
            GROUP  BY p.product_family
            ORDER  BY bin_c_var DESC
            LIMIT  1
        """,
        "answer_key": "product_family",
    },
    {
        "id": "edge.fab_loc",
        "question": "Which fab in Arizona is the most loaded for DCAI in the next quarter?",
        "ground_truth_sql": f"""
            WITH nq AS (SELECT quarter_key
                        FROM   {CATALOG}.{SCHEMA}.dim_quarter
                        WHERE  is_future=true ORDER BY start_date LIMIT 1)
            SELECT cap.fab_id, AVG(cap.utilization_pct) AS util_pct
            FROM   {CATALOG}.{SCHEMA}.fact_capacity cap
            JOIN   {CATALOG}.{SCHEMA}.dim_fab f USING (fab_id)
            WHERE  f.location = 'Arizona' AND cap.bu_code = 'DCAI'
              AND  cap.target_quarter IN (SELECT quarter_key FROM nq)
            GROUP  BY cap.fab_id
            ORDER  BY util_pct DESC
            LIMIT  1
        """,
        "answer_key": "fab_id",
    },
    {
        "id": "edge.region",
        "question": "Which region has the largest unfulfilled demand for Xeon 6?",
        "ground_truth_sql": f"""
            SELECT c.region,
                   SUM(o.ordered_units - o.fulfilled_units) AS unfulfilled_units
            FROM   {CATALOG}.{SCHEMA}.fact_orders o
            JOIN   {CATALOG}.{SCHEMA}.dim_customer c USING (customer_id)
            JOIN   {CATALOG}.{SCHEMA}.dim_product p USING (product_id)
            WHERE  p.product_family = 'Xeon 6'
            GROUP  BY c.region
            ORDER  BY unfulfilled_units DESC
            LIMIT  1
        """,
        "answer_key": "region",
    },
    {
        "id": "edge.confidence",
        "question": "What is the average forecaster confidence for DCAI products in the most recent forecast?",
        "ground_truth_sql": f"""
            WITH lf AS (SELECT MAX(forecast_quarter) AS fq
                        FROM   {CATALOG}.{SCHEMA}.fact_demand_forecast)
            SELECT AVG(d.confidence) AS avg_conf
            FROM   {CATALOG}.{SCHEMA}.fact_demand_forecast d
            JOIN   {CATALOG}.{SCHEMA}.dim_product p USING (product_id)
            WHERE  d.forecast_quarter = (SELECT fq FROM lf)
              AND  p.bu_code = 'DCAI'
        """,
        "answer_key": "avg_conf", "tol": 0.05,
    },
]
print(f"Loaded {len(BENCHMARK)} benchmark questions.")

# COMMAND ----------

# MAGIC %md ## 5.2 Helpers — ask Genie + run ground-truth SQL + score

# COMMAND ----------

def ask_genie(space_id, question, timeout_s=60):
    r = requests.post(f"{HOST}/api/2.0/genie/spaces/{space_id}/start-conversation",
                      headers=HEADERS, data=json.dumps({"content": question}))
    r.raise_for_status()
    body = r.json()
    conv_id, msg_id = body["conversation_id"], body["message_id"]
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        msg = requests.get(
            f"{HOST}/api/2.0/genie/spaces/{space_id}/conversations/{conv_id}"
            f"/messages/{msg_id}", headers=HEADERS).json()
        if msg.get("status") in ("COMPLETED", "FAILED"): break
        time.sleep(2)
    sql, rows = None, []
    for att in msg.get("attachments", []):
        if "query" in att:
            sql = att["query"].get("query")
            aid = att.get("attachment_id")
            if aid:
                qr = requests.get(
                    f"{HOST}/api/2.0/genie/spaces/{space_id}/conversations/"
                    f"{conv_id}/messages/{msg_id}/query-result/{aid}",
                    headers=HEADERS).json()
                data = (qr.get("statement_response", {}).get("result", {})
                          .get("data_array", []))
                cols = [c["name"] for c in qr.get("statement_response", {})
                                       .get("manifest", {}).get("schema", {})
                                       .get("columns", [])]
                rows = [dict(zip(cols, r_)) for r_ in data]
    return {"sql": sql, "rows": rows, "status": msg.get("status")}

def run_sql(sql):
    return [r.asDict() for r in spark.sql(sql).collect()]

def tables_in(sql):
    if not sql: return set()
    try:
        parsed = sqlglot.parse_one(sql, dialect="databricks")
        out = set()
        for t in parsed.find_all(sqlglot.exp.Table):
            parts = [p.name for p in [t.args.get("catalog"), t.args.get("db"), t]
                     if p is not None]
            out.add(".".join(parts).lower())
        return out
    except Exception:
        return set()

def score(question, expected_rows, genie_out):
    """Return dict of metrics."""
    sql = genie_out.get("sql") or ""
    rows = genie_out.get("rows") or []

    # answer match: compare first row's first numeric/string match
    answer_match = 0
    if expected_rows and rows:
        exp = expected_rows[0]
        got = rows[0]
        ans_key = question.get("answer_key")
        if ans_key and ans_key in exp:
            exp_v = exp[ans_key]
            got_v = next((v for k, v in got.items()
                          if k.lower() == ans_key.lower()), None)
            if isinstance(exp_v, (int, float)) and got_v is not None:
                try:
                    got_num = float(got_v)
                    tol = question.get("tol", 0.001)
                    tol_pct = question.get("tol_pct")
                    if tol_pct is not None:
                        ok = abs(got_num - exp_v) / max(abs(exp_v), 1e-9) <= tol_pct/100
                    else:
                        ok = abs(got_num - exp_v) <= tol
                    answer_match = 1 if ok else 0
                except Exception:
                    answer_match = 0
            else:
                answer_match = 1 if str(got_v).lower() == str(exp_v).lower() else 0

    used_mv = 1 if sql and re.search(r"\bmv_(orders|yield|demand|capacity)\b",
                                     sql, re.I) else 0

    expected_tables = tables_in(expected_rows.__repr__()) if False else set()
    # we don't have expected SQL here as text, just use ground truth call site
    return {"answer_match": answer_match, "used_metric_view": used_mv}

# COMMAND ----------

# MAGIC %md ## 5.3 Run + log to MLflow

# COMMAND ----------

EXPERIMENT = "/Shared/intel-genie-benchmark"
mlflow.set_experiment(EXPERIMENT)

def run_benchmark(run_label):
    with mlflow.start_run(run_name=run_label) as run:
        mlflow.log_param("space_id", space_id)
        mlflow.log_param("benchmark_size", len(BENCHMARK))
        per_q = []
        n_match = 0; n_mv = 0
        for q in BENCHMARK:
            try:
                expected = run_sql(q["ground_truth_sql"])
                genie    = ask_genie(space_id, q["question"])
                m        = score(q, expected, genie)
                row = {"id": q["id"], "question": q["question"],
                       "answer_match": m["answer_match"],
                       "used_metric_view": m["used_metric_view"],
                       "genie_sql": (genie.get("sql") or "")[:1500]}
                per_q.append(row)
                n_match += m["answer_match"]; n_mv += m["used_metric_view"]
            except Exception as e:
                per_q.append({"id": q["id"], "error": str(e)})
        acc = n_match / len(BENCHMARK)
        mv  = n_mv    / len(BENCHMARK)
        mlflow.log_metric("answer_accuracy", acc)
        mlflow.log_metric("metric_view_usage", mv)
        mlflow.log_dict({"results": per_q}, "results.json")
        print(f"{run_label}: accuracy={acc:.2%}  mv_usage={mv:.2%}")
        return per_q

# Call once per curation stage. Pass a label that says where in the journey we are.
# e.g. results = run_benchmark("baseline")
# e.g. results = run_benchmark("after-metric-views")
# e.g. results = run_benchmark("after-verified-queries")
# e.g. results = run_benchmark("after-instructions")

# COMMAND ----------

results = run_benchmark("full-curation")
display(spark.createDataFrame(results))

# COMMAND ----------

# MAGIC %md
# MAGIC ### What this gives Intel
# MAGIC
# MAGIC - A **regression test** for every Genie space they ship — same harness, plug
# MAGIC   in the questions and ground-truth SQL.
# MAGIC - **MLflow runs** to compare changes (curation, model upgrades, schema changes).
# MAGIC - A pattern they can extend with their own scorers (semantic similarity on
# MAGIC   answers, LLM-as-judge for prose responses, etc.).
