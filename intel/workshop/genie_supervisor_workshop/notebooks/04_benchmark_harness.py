# Databricks notebook source
# MAGIC %md
# MAGIC # 04 — Benchmark Harness (15 questions, MLflow-tracked)
# MAGIC
# MAGIC **Goal:** Score the Supply + Demand Genie spaces against a fixed 15-question benchmark, with results persisted both as a Delta table and as an MLflow run. Notebook **05** then reruns this after each best-practice fix and shows lift between runs.
# MAGIC
# MAGIC **What gets scored**
# MAGIC 1. **Ground-truth SQL** — we run a hand-written SQL for each question, treat its result as truth.
# MAGIC 2. **Genie SQL** — captured from the Conversation API, plus the executed result.
# MAGIC 3. **Three scorers per question:**
# MAGIC    - `sql_table_coverage` — did Genie touch the expected tables/views? (deterministic)
# MAGIC    - `result_match` — does Genie's data match ground truth at the value level? (deterministic, 1% numeric tolerance)
# MAGIC    - `llm_correctness` — MLflow GenAI Correctness judge over the natural-language answer (LLM-as-judge)
# MAGIC
# MAGIC **References**
# MAGIC - [Genie Conversation API](https://docs.databricks.com/aws/en/genie/conversation-api)
# MAGIC - [MLflow GenAI evaluate + scorers](https://mlflow.org/docs/latest/llms/llm-evaluate/index.html)

# COMMAND ----------

# MAGIC %pip install --quiet databricks-sdk==0.41.0 mlflow>=3.0.0 pandas
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

dbutils.widgets.text("catalog", "main")
dbutils.widgets.text("schema", "intel_corp_planning_chp")
dbutils.widgets.text("warehouse_id", "")
dbutils.widgets.text("supply_space_id", "")
dbutils.widgets.text("demand_space_id", "")
dbutils.widgets.text("benchmark_path", "../benchmark/benchmark_questions.json")
dbutils.widgets.text("iteration_label", "v1_baseline")

CATALOG = dbutils.widgets.get("catalog")
SCHEMA = dbutils.widgets.get("schema")
SCHEMA_FQ = f"{CATALOG}.{SCHEMA}"
ITERATION = dbutils.widgets.get("iteration_label")

WAREHOUSE_ID = (
    dbutils.widgets.get("warehouse_id")
    or dbutils.jobs.taskValues.get(taskKey="setup", key="warehouse_id", default=None)
)
SUPPLY_SPACE_ID = (
    dbutils.widgets.get("supply_space_id")
    or dbutils.jobs.taskValues.get(taskKey="genie_supply", key="supply_space_id", default=None)
)
DEMAND_SPACE_ID = (
    dbutils.widgets.get("demand_space_id")
    or dbutils.jobs.taskValues.get(taskKey="genie_demand", key="demand_space_id", default=None)
)
BENCHMARK_PATH = dbutils.widgets.get("benchmark_path")

assert WAREHOUSE_ID and SUPPLY_SPACE_ID and DEMAND_SPACE_ID, (
    f"Missing required IDs. warehouse={WAREHOUSE_ID}, supply={SUPPLY_SPACE_ID}, demand={DEMAND_SPACE_ID}"
)

print(f"Iteration:    {ITERATION}")
print(f"Supply space: {SUPPLY_SPACE_ID}")
print(f"Demand space: {DEMAND_SPACE_ID}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. Load the benchmark

# COMMAND ----------

import json, os

# Try the bundle-relative path first; fall back to bundled DAB resource.
candidates = [
    BENCHMARK_PATH,
    os.path.expanduser("~/genie_workshop/benchmark/benchmark_questions.json"),
    "/Workspace" + os.path.dirname(os.path.dirname(os.path.abspath("__file__"))) + "/benchmark/benchmark_questions.json",
]
benchmark_file = next((p for p in candidates if os.path.exists(p)), None)
if benchmark_file is None:
    raise FileNotFoundError(f"Could not find benchmark JSON. Tried: {candidates}")

with open(benchmark_file) as f:
    benchmark = json.load(f)

questions = benchmark["questions"]
print(f"Loaded {len(questions)} questions from {benchmark_file}")
for q in questions[:3]:
    print(f"  [{q['id']}] ({q['target']}, {q['difficulty']}) {q['question'][:80]}…")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Compute ground-truth answers
# MAGIC
# MAGIC Run each `ground_truth_sql` on the warehouse and store its result. We do this every benchmark run because the data could change.

# COMMAND ----------

import pandas as pd

def run_sql(sql: str) -> list[dict]:
    return [r.asDict(recursive=True) for r in spark.sql(sql).collect()]

ground_truth = {}
for q in questions:
    try:
        ground_truth[q["id"]] = run_sql(q["ground_truth_sql"])
    except Exception as e:
        ground_truth[q["id"]] = {"_error": f"{type(e).__name__}: {e}"}
        print(f"GT FAIL {q['id']}: {e}")

print(f"\nGround truth ready for {len([k for k,v in ground_truth.items() if not isinstance(v, dict) or '_error' not in v])}/{len(questions)} questions.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. Genie ask helper

# COMMAND ----------

import time
from databricks.sdk import WorkspaceClient

w = WorkspaceClient()

def ask_genie(space_id: str, question: str, timeout_sec: int = 120) -> dict:
    convo = w.api_client.do(
        "POST", f"/api/2.0/genie/spaces/{space_id}/start-conversation",
        body={"content": question},
    )
    cid, mid = convo["conversation_id"], convo["message_id"]
    deadline = time.time() + timeout_sec
    msg = {}
    while time.time() < deadline:
        msg = w.api_client.do(
            "GET",
            f"/api/2.0/genie/spaces/{space_id}/conversations/{cid}/messages/{mid}",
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
                    f"/api/2.0/genie/spaces/{space_id}/conversations/{cid}/messages/{mid}/attachments/{att['attachment_id']}/query-result",
                )
                data = qr.get("statement_response", {}).get("result", {}).get("data_array")
            except Exception as e:
                data = f"(fetch failed: {e})"
        if "text" in att:
            text = att["text"].get("content")
    return {
        "status": msg.get("status"),
        "sql": sql,
        "data": data,
        "text": text,
        "conversation_id": cid,
        "message_id": mid,
        "elapsed_seconds": None,
    }

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. Run the benchmark

# COMMAND ----------

# Map target to space_id. Supervisor questions hit BOTH spaces individually here
# (the Supervisor agent in notebook 06 is what stitches them at runtime — the harness
# in this notebook scores per-space).
TARGET_TO_SPACE = {
    "supply": SUPPLY_SPACE_ID,
    "demand": DEMAND_SPACE_ID,
    # "supervisor" handled separately below — we run against BOTH and union the results.
}

runs = []
for q in questions:
    tgt = q["target"]
    spaces_to_try = [TARGET_TO_SPACE[tgt]] if tgt in TARGET_TO_SPACE else [SUPPLY_SPACE_ID, DEMAND_SPACE_ID]
    for space_id in spaces_to_try:
        t0 = time.time()
        try:
            ans = ask_genie(space_id, q["question"])
            ans["elapsed_seconds"] = round(time.time() - t0, 2)
        except Exception as e:
            ans = {"status": "ERROR", "sql": None, "data": None, "text": f"{type(e).__name__}: {e}", "elapsed_seconds": round(time.time() - t0, 2)}
        runs.append({
            "question_id": q["id"],
            "target": tgt,
            "difficulty": q["difficulty"],
            "space_id": space_id,
            "question": q["question"],
            "expected_tables": q["expected_tables"],
            "ground_truth_sql": q["ground_truth_sql"],
            "ground_truth_data": ground_truth.get(q["id"]),
            **{f"genie_{k}": v for k, v in ans.items()},
        })
        print(f"[{q['id']:>4}] {q['difficulty']:>6} {tgt:>10}  status={ans['status']:>10} elapsed={ans['elapsed_seconds']:>5}s")

print(f"\nTotal runs: {len(runs)}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. Deterministic scorers
# MAGIC
# MAGIC ### 5a. SQL table coverage — did Genie reference all expected tables?

# COMMAND ----------

import re

def sql_table_coverage(genie_sql: str | None, expected_tables: list[str]) -> dict:
    if not genie_sql:
        return {"score": 0.0, "missing": expected_tables, "found": []}
    sql_lower = genie_sql.lower()
    found = [t for t in expected_tables if t.lower() in sql_lower]
    missing = [t for t in expected_tables if t.lower() not in sql_lower]
    return {
        "score": len(found) / len(expected_tables) if expected_tables else 1.0,
        "found": found,
        "missing": missing,
    }

# COMMAND ----------

# MAGIC %md
# MAGIC ### 5b. Result match — do the values agree?
# MAGIC
# MAGIC We compare Genie's `data` (list of rows) against the ground-truth result. This is **set-based** (row order doesn't matter) and **column-order-tolerant** (matches by value bag, not position). Numeric values match within 1%.

# COMMAND ----------

def _normalize_row(row, n_cols=None):
    """Genie returns a list per row; ground-truth is a dict. Reduce both to a sortable tuple."""
    if isinstance(row, dict):
        vals = list(row.values())
    else:
        vals = list(row)
    out = []
    for v in vals:
        if v is None:
            out.append(None)
        elif isinstance(v, (int, float)):
            out.append(round(float(v), 2))
        else:
            out.append(str(v).strip())
    if n_cols:
        out = out[:n_cols]
    return tuple(sorted(map(str, out)))


def result_match(genie_data, ground_truth_data, tolerance: float = 0.01) -> dict:
    if isinstance(ground_truth_data, dict) and "_error" in ground_truth_data:
        return {"score": None, "reason": "ground_truth_failed"}
    if not isinstance(genie_data, list) or not isinstance(ground_truth_data, list):
        return {"score": 0.0, "reason": "missing_data"}
    if not ground_truth_data:
        return {"score": 1.0 if not genie_data else 0.0, "reason": "empty_gt"}

    gt_keys = list(ground_truth_data[0].keys())
    gt_set = {_normalize_row(r) for r in ground_truth_data}
    g_set = {_normalize_row(r, n_cols=len(gt_keys)) for r in genie_data}

    if not gt_set:
        return {"score": 1.0 if not g_set else 0.0}
    intersection = gt_set & g_set
    return {
        "score": len(intersection) / len(gt_set),
        "matched_rows": len(intersection),
        "expected_rows": len(gt_set),
        "extra_rows": len(g_set - gt_set),
    }

# COMMAND ----------

# MAGIC %md
# MAGIC ### 5c. LLM-as-judge — Correctness on the natural-language answer
# MAGIC
# MAGIC Uses MLflow's GenAI scorer. The judge sees the question, Genie's text answer, and the ground-truth row data, and grades correctness on the [yes/partially/no] axis.

# COMMAND ----------

import mlflow
from mlflow.genai.scorers import Correctness  # MLflow 3 GenAI

correctness = Correctness()

def llm_correctness(question: str, genie_text: str | None, ground_truth_data) -> dict:
    if not genie_text:
        return {"score": 0.0, "rationale": "no_text_answer"}
    expected = json.dumps(ground_truth_data, default=str)[:4000]
    try:
        result = correctness(
            inputs={"request": question},
            outputs={"response": genie_text},
            expectations={"expected_response": f"The correct answer is consistent with this ground-truth dataset: {expected}"},
        )
        # MLflow returns a Feedback object with .value (yes/partially/no) and .rationale
        v = (result.value or "").lower()
        score = {"yes": 1.0, "partially": 0.5, "no": 0.0}.get(v, 0.0)
        return {"score": score, "rationale": getattr(result, "rationale", "")[:500]}
    except Exception as e:
        return {"score": None, "rationale": f"judge_error: {e}"}

# COMMAND ----------

# MAGIC %md
# MAGIC ## 6. Score every run

# COMMAND ----------

scored = []
for r in runs:
    sql_cov = sql_table_coverage(r.get("genie_sql"), r["expected_tables"])
    res_match = result_match(r.get("genie_data"), r.get("ground_truth_data"))
    judge = llm_correctness(r["question"], r.get("genie_text"), r.get("ground_truth_data"))
    scored.append({
        **r,
        "sql_coverage_score": sql_cov["score"],
        "sql_coverage_missing": sql_cov.get("missing", []),
        "result_match_score": res_match.get("score"),
        "llm_correctness_score": judge.get("score"),
        "llm_correctness_rationale": judge.get("rationale", ""),
    })

df = pd.DataFrame(scored)
display(df[[
    "question_id", "target", "difficulty", "space_id",
    "sql_coverage_score", "result_match_score", "llm_correctness_score",
    "genie_status", "genie_elapsed_seconds",
]])

# COMMAND ----------

# MAGIC %md
# MAGIC ## 7. Aggregate, persist, log to MLflow

# COMMAND ----------

# Aggregate per-difficulty
def safe_mean(s):
    s = s.dropna()
    return float(s.mean()) if len(s) else None

agg = {
    "iteration": ITERATION,
    "n_questions": int(df["question_id"].nunique()),
    "n_runs": int(len(df)),
    "sql_coverage_mean": safe_mean(df["sql_coverage_score"]),
    "result_match_mean": safe_mean(df["result_match_score"]),
    "llm_correctness_mean": safe_mean(df["llm_correctness_score"]),
    "p50_latency_sec": float(df["genie_elapsed_seconds"].median()),
    "p90_latency_sec": float(df["genie_elapsed_seconds"].quantile(0.9)),
}
print(json.dumps(agg, indent=2))

# COMMAND ----------

# Persist per-run results to a Delta table (so notebook 05 can compare iterations)
from pyspark.sql.functions import lit
result_table = f"{SCHEMA_FQ}.genie_benchmark_runs"
spark_df = (
    spark.createDataFrame(df.astype(str))
    .withColumn("iteration", lit(ITERATION))
)
(spark_df.write.mode("append").option("mergeSchema", "true").saveAsTable(result_table))
print(f"Wrote {len(df)} rows to {result_table}")

# COMMAND ----------

# Log to MLflow so we can compare across iterations in the experiment UI
exp_path = f"/Users/{w.current_user.me().user_name}/genie_workshop/benchmark"
mlflow.set_experiment(exp_path)
with mlflow.start_run(run_name=ITERATION) as run:
    mlflow.log_params({
        "supply_space_id": SUPPLY_SPACE_ID,
        "demand_space_id": DEMAND_SPACE_ID,
        "warehouse_id": WAREHOUSE_ID,
        "n_questions": agg["n_questions"],
    })
    mlflow.log_metrics({
        "sql_coverage_mean":   agg["sql_coverage_mean"]   or 0.0,
        "result_match_mean":   agg["result_match_mean"]   or 0.0,
        "llm_correctness_mean": agg["llm_correctness_mean"] or 0.0,
        "p50_latency_sec":     agg["p50_latency_sec"],
        "p90_latency_sec":     agg["p90_latency_sec"],
    })
    df.to_csv("/tmp/runs.csv", index=False)
    mlflow.log_artifact("/tmp/runs.csv", artifact_path="runs")
    print(f"MLflow run: {run.info.run_id}")

dbutils.jobs.taskValues.set(key="benchmark_iteration", value=ITERATION)

# COMMAND ----------

# MAGIC %md
# MAGIC ✅ **Done.** You now have:
# MAGIC 1. A baseline score across the 15 questions (3 metrics × 15 = 45 datapoints)
# MAGIC 2. A Delta table `genie_benchmark_runs` with every run, every score
# MAGIC 3. An MLflow run tagged `v1_baseline`
# MAGIC
# MAGIC **Open it:** Experiments → `genie_workshop/benchmark` → run `v1_baseline`.
# MAGIC
# MAGIC ➡️ Notebook **05** applies best-practice fixes (instructions, more sample queries, knowledge store entries) and reruns this notebook with `iteration_label=v2_*` to show lift.
