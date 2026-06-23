# Databricks notebook source
# MAGIC %md
# MAGIC # Intel Corp Planning — Synthetic Data Generator
# MAGIC
# MAGIC Generates the 9 tables described in `SCHEMA.md` and writes them to `workshop.corp_planning.*`.
# MAGIC
# MAGIC The data is **shaped to make the 3 anchor benchmark questions answerable with defensible numbers**:
# MAGIC 1. Yield/binning variance vs forecast
# MAGIC 2. Unfulfilled demand by segment/product
# MAGIC 3. Demand trend next 2–4Q + capacity by BU
# MAGIC
# MAGIC We deliberately inject signal (e.g., one BU is over-loaded; one product family is under-yielding) so the demo finds non-trivial answers.

# COMMAND ----------

# MAGIC %pip install -q faker
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

CATALOG = "workshop"
SCHEMA  = "corp_planning"
SEED    = 42

import random, hashlib, math
from datetime import date, timedelta
import numpy as np
import pandas as pd
from faker import Faker

random.seed(SEED)
np.random.seed(SEED)
fake = Faker(); Faker.seed(SEED)

spark.sql(f"CREATE CATALOG IF NOT EXISTS {CATALOG}")
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA}")
spark.sql(f"USE CATALOG {CATALOG}")
spark.sql(f"USE SCHEMA {SCHEMA}")

# COMMAND ----------

# MAGIC %md ## 1. Dimensions

# COMMAND ----------

bus = pd.DataFrame([
    ("CCG",      "Client Computing Group"),
    ("DCAI",     "Data Center & AI"),
    ("NEX",      "Network & Edge"),
    ("FOUNDRY",  "Intel Foundry"),
    ("MOBILEYE", "Mobileye"),
], columns=["bu_code", "bu_name"])

# Product families per BU + how many SKUs to mint per family
families = {
    "CCG":      [("Core Ultra", 6), ("Core i9", 3), ("Core i7", 3)],
    "DCAI":     [("Xeon 6", 4), ("Xeon Sapphire", 3), ("Gaudi 3", 2)],
    "NEX":      [("Atom Edge", 3), ("Ethernet 800G", 2)],
    "FOUNDRY":  [("18A Tile", 2), ("20A Tile", 2)],
    "MOBILEYE": [("EyeQ7", 2), ("EyeQ6", 2)],
}

products = []
pid = 1
for bu, fams in families.items():
    for fam, n in fams:
        for k in range(n):
            sku = f"{fam.upper().replace(' ', '-')}-{k+1:03d}"
            node = random.choice([18, 20, 24, 32])
            launch_yr = random.choice([2023, 2024, 2025])
            launch_q  = random.choice([1, 2, 3, 4])
            target_bin = random.choice(["A", "B", "C"])
            products.append((
                f"PROD-{bu}-{pid:04d}", sku, fam, bu, node, target_bin,
                f"{launch_yr}Q{launch_q}"
            ))
            pid += 1
products = pd.DataFrame(products, columns=[
    "product_id", "sku", "product_family", "bu_code",
    "process_node_nm", "target_bin", "launch_quarter"
])

segments = ["Hyperscaler", "OEM", "Channel", "Auto OEM", "Government"]
regions  = ["NA", "EMEA", "APAC", "China"]

cust_rows = []
for i in range(1, 21):
    cust_rows.append((
        f"CUST-{i:04d}",
        fake.company().replace(",", ""),
        random.choice(segments),
        random.choice(regions),
    ))
customers = pd.DataFrame(cust_rows, columns=[
    "customer_id", "customer_name", "customer_segment", "region"
])

fabs = pd.DataFrame([
    ("FAB-AZ-01", "Ocotillo Fab 42",  "Arizona", "front_end"),
    ("FAB-OR-01", "Ronler Acres D1X", "Oregon",  "front_end"),
    ("FAB-IE-01", "Leixlip Fab 34",   "Ireland", "front_end"),
    ("FAB-IL-01", "Kiryat Gat Fab 28","Israel",  "front_end"),
    ("FAB-NM-01", "Rio Rancho ATM",   "New Mexico","back_end"),
    ("FAB-MY-01", "Penang ATM",       "Malaysia","back_end"),
], columns=["fab_id", "fab_name", "location", "fab_type"])

# Quarter dimension: 2023Q1 through 2026Q4
qrows = []
today = date(2026, 4, 28)  # workshop "now"
for y in range(2023, 2027):
    for q in range(1, 5):
        sm = (q - 1) * 3 + 1
        em = sm + 2
        start = date(y, sm, 1)
        end   = (date(y, em + 1, 1) - timedelta(days=1)) if em < 12 else date(y, 12, 31)
        qrows.append((f"{y}Q{q}", y, q, start, end, start > today))
quarters = pd.DataFrame(qrows, columns=[
    "quarter_key", "year", "q", "start_date", "end_date", "is_future"
])

print(f"Products: {len(products)} | Customers: {len(customers)} | "
      f"Fabs: {len(fabs)} | Quarters: {len(quarters)}")

# COMMAND ----------

# MAGIC %md ## 2. Fact tables — with intentional signal
# MAGIC
# MAGIC We want the demo to find:
# MAGIC - **Gaudi 3** family yielding ~10pp below forecast → *yield variance answer*
# MAGIC - **Hyperscaler** segment + **Xeon 6** SKUs partially fulfilled → *unfulfilled demand answer*
# MAGIC - **DCAI** BU capacity over 95% loaded for next 4 quarters → *capacity loading answer*

# COMMAND ----------

quarter_keys = quarters["quarter_key"].tolist()
past_keys    = quarters[~quarters["is_future"]]["quarter_key"].tolist()
future_keys  = quarters[quarters["is_future"]]["quarter_key"].tolist()

# 2a. fact_demand_forecast — rolling forecast
demand_rows = []
fid = 1
for fcst_q in quarter_keys:
    fcst_idx = quarter_keys.index(fcst_q)
    # forecast horizons: current + next 4 quarters
    horizons = quarter_keys[fcst_idx:fcst_idx + 5]
    for tgt_q in horizons:
        for _, p in products.iterrows():
            # not every product has demand every quarter
            if random.random() < 0.4:
                continue
            cust_sample = customers.sample(n=random.randint(1, 4), random_state=fid % 1000)
            for _, c in cust_sample.iterrows():
                base = np.random.lognormal(mean=8, sigma=0.6)
                # DCAI demand grows hard
                if p["bu_code"] == "DCAI":
                    h = horizons.index(tgt_q)
                    base *= (1.0 + 0.18 * h)
                # Hyperscalers are big
                if c["customer_segment"] == "Hyperscaler":
                    base *= 3.0
                units = max(50, int(base * 100))
                price = float(np.random.uniform(80, 1500))
                demand_rows.append((
                    f"DF-{fid:08d}", fcst_q, tgt_q, p["product_id"], c["customer_id"],
                    units, round(units * price, 2), round(np.random.uniform(0.55, 0.95), 2),
                ))
                fid += 1

demand = pd.DataFrame(demand_rows, columns=[
    "forecast_id","forecast_quarter","target_quarter","product_id","customer_id",
    "forecast_units","forecast_revenue_usd","confidence",
])
print(f"fact_demand_forecast rows: {len(demand):,}")

# COMMAND ----------

# 2b. fact_orders — committed demand, with intentional shortfall on Hyperscaler/Xeon-6
order_rows = []
oid = 1
for _, p in products.iterrows():
    is_xeon6_hyper = p["product_family"] == "Xeon 6"
    for tgt_q in past_keys + future_keys[:2]:  # orders only for past + near-future
        for _, c in customers.iterrows():
            if random.random() < 0.6:
                continue
            ordered = int(np.random.lognormal(8, 0.7) * 50)
            ordered = max(20, ordered)
            # Hyperscaler + Xeon 6 → 60–75% fulfillment
            if is_xeon6_hyper and c["customer_segment"] == "Hyperscaler":
                fulfilled = int(ordered * np.random.uniform(0.60, 0.75))
            elif p["bu_code"] == "DCAI":
                fulfilled = int(ordered * np.random.uniform(0.80, 0.95))
            else:
                fulfilled = int(ordered * np.random.uniform(0.92, 1.00))
            fulfilled = min(ordered, fulfilled)
            status = ("fulfilled" if fulfilled == ordered
                      else "partial" if fulfilled > 0 else "open")
            price = float(np.random.uniform(80, 1500))
            qrow = quarters[quarters["quarter_key"] == tgt_q].iloc[0]
            ord_date = qrow["start_date"] - timedelta(days=random.randint(30, 120))
            order_rows.append((
                f"ORD-{oid:08d}", ord_date, tgt_q, p["product_id"], c["customer_id"],
                ordered, fulfilled, status, round(fulfilled * price, 2),
            ))
            oid += 1

orders = pd.DataFrame(order_rows, columns=[
    "order_id","order_date","target_quarter","product_id","customer_id",
    "ordered_units","fulfilled_units","order_status","revenue_usd",
])
print(f"fact_orders rows: {len(orders):,}")

# COMMAND ----------

# 2c. fact_supply_plan
supply_rows = []
spid = 1
front_fabs = fabs[fabs["fab_type"] == "front_end"]["fab_id"].tolist()
back_fabs  = fabs[fabs["fab_type"] == "back_end"]["fab_id"].tolist()

for tgt_q in quarter_keys:
    for _, p in products.iterrows():
        for fab in random.sample(front_fabs, k=random.randint(1, 2)):
            wafer_starts = random.randint(2000, 8000)
            die_per_wafer = random.randint(400, 900)
            die_output = wafer_starts * die_per_wafer
            supply_rows.append((
                f"SP-{spid:06d}", tgt_q, p["product_id"], fab,
                wafer_starts, die_output, 0
            ))
            spid += 1
        for fab in [random.choice(back_fabs)]:
            assembled = random.randint(800_000, 4_000_000)
            supply_rows.append((
                f"SP-{spid:06d}", tgt_q, p["product_id"], fab,
                0, 0, assembled
            ))
            spid += 1

supply = pd.DataFrame(supply_rows, columns=[
    "supply_plan_id","target_quarter","product_id","fab_id",
    "planned_wafer_starts","planned_die_output","planned_units_assembled",
])
print(f"fact_supply_plan rows: {len(supply):,}")

# COMMAND ----------

# 2d. fact_yield — Gaudi 3 underperforms vs forecast
yield_rows = []
lid = 1
for _, p in products.iterrows():
    is_gaudi = p["product_family"] == "Gaudi 3"
    for tgt_q in past_keys:
        for _ in range(random.randint(2, 5)):  # multiple lots per product/quarter
            fab = random.choice(front_fabs)
            wafers = random.randint(50, 300)
            dpw = random.randint(400, 900)
            forecast_yield = round(np.random.uniform(78, 92), 2)
            actual_yield = forecast_yield + np.random.normal(0, 1.5)
            if is_gaudi:
                actual_yield -= np.random.uniform(8, 12)  # systemic shortfall
            actual_yield = max(40.0, min(99.0, actual_yield))
            total_die = wafers * dpw
            die_pass = int(total_die * actual_yield / 100.0)
            die_fail = total_die - die_pass

            f_a = round(np.random.uniform(0.20, 0.35), 2)
            f_b = round(np.random.uniform(0.40, 0.55), 2)
            f_c = round(max(0.0, 1.0 - f_a - f_b), 2)
            # Gaudi shifts more parts down to bin C
            if is_gaudi:
                actual_a = max(0.05, f_a - np.random.uniform(0.08, 0.15))
                actual_c = min(0.85, f_c + np.random.uniform(0.10, 0.20))
                actual_b = max(0.05, 1.0 - actual_a - actual_c)
            else:
                actual_a = max(0.05, f_a + np.random.normal(0, 0.02))
                actual_b = max(0.05, f_b + np.random.normal(0, 0.02))
                actual_c = max(0.05, 1.0 - actual_a - actual_b)
            bin_a = int(die_pass * actual_a)
            bin_b = int(die_pass * actual_b)
            bin_c = die_pass - bin_a - bin_b

            qrow = quarters[quarters["quarter_key"] == tgt_q].iloc[0]
            close_date = qrow["start_date"] + timedelta(days=random.randint(5, 80))

            yield_rows.append((
                f"LOT-{lid:07d}", close_date, tgt_q, p["product_id"], fab,
                wafers, dpw, die_pass, die_fail,
                round(actual_yield, 2),
                bin_a, bin_b, bin_c,
                forecast_yield,
                round(f_a * 100, 2), round(f_b * 100, 2), round(f_c * 100, 2),
            ))
            lid += 1

yields = pd.DataFrame(yield_rows, columns=[
    "lot_id","lot_close_date","target_quarter","product_id","fab_id",
    "wafers_in","die_per_wafer","die_pass","die_fail","yield_pct",
    "bin_a_units","bin_b_units","bin_c_units",
    "forecast_yield_pct","forecast_bin_a_share","forecast_bin_b_share","forecast_bin_c_share",
])
print(f"fact_yield rows: {len(yields):,}")

# COMMAND ----------

# 2e. fact_capacity — DCAI is overloaded
cap_rows = []
cid = 1
for tgt_q in quarter_keys:
    for _, b in bus.iterrows():
        for fab in front_fabs:
            cap = random.randint(8000, 15000)
            base_load = np.random.uniform(0.55, 0.85)
            if b["bu_code"] == "DCAI" and tgt_q in future_keys[:4]:
                base_load = np.random.uniform(0.95, 1.05)
            loaded = int(cap * base_load)
            util = round(loaded / cap * 100, 2)
            cap_rows.append((
                f"CAP-{cid:06d}", tgt_q, b["bu_code"], fab, cap, loaded, util,
            ))
            cid += 1

capacity = pd.DataFrame(cap_rows, columns=[
    "capacity_id","target_quarter","bu_code","fab_id",
    "capacity_wafer_starts","loaded_wafer_starts","utilization_pct",
])
print(f"fact_capacity rows: {len(capacity):,}")

# COMMAND ----------

# MAGIC %md ## 3. Persist to Unity Catalog with table comments

# COMMAND ----------

def write_table(df: pd.DataFrame, name: str, comment: str, col_comments: dict):
    sdf = spark.createDataFrame(df)
    full = f"{CATALOG}.{SCHEMA}.{name}"
    (sdf.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(full))
    spark.sql(f"COMMENT ON TABLE {full} IS '{comment}'")
    for col, c in col_comments.items():
        spark.sql(f"ALTER TABLE {full} ALTER COLUMN {col} COMMENT '{c}'")
    print(f"  wrote {full}: {df.shape[0]:,} rows")

write_table(bus, "dim_business_unit",
    "Intel business units (CCG, DCAI, NEX, FOUNDRY, MOBILEYE).",
    {"bu_code": "Short BU code, primary key.",
     "bu_name": "Full business unit name."})

write_table(products, "dim_product",
    "Product master. One row per SKU. Joined to fact tables on product_id.",
    {"product_id": "Surrogate primary key for product.",
     "sku": "Marketed SKU name.",
     "product_family": "Product family, e.g. Core Ultra, Xeon 6, Gaudi 3.",
     "bu_code": "Owning business unit, FK to dim_business_unit.",
     "process_node_nm": "Process node in nanometers.",
     "target_bin": "Target marketing bin (A=premium, B=standard, C=value).",
     "launch_quarter": "Quarter the SKU launched, e.g. 2024Q3."})

write_table(customers, "dim_customer",
    "Customer master with segment and region.",
    {"customer_id": "Customer primary key.",
     "customer_name": "Customer display name.",
     "customer_segment": "One of Hyperscaler, OEM, Channel, Auto OEM, Government.",
     "region": "NA, EMEA, APAC, China."})

write_table(fabs, "dim_fab",
    "Fab and assembly/test sites. fab_type=front_end means wafer fabs; back_end means assembly/test.",
    {"fab_id": "Fab primary key.",
     "fab_name": "Fab display name.",
     "location": "Geographic location.",
     "fab_type": "front_end (wafer fab) or back_end (assembly/test)."})

write_table(quarters, "dim_quarter",
    "Calendar quarter dimension covering 2023Q1–2026Q4. is_future=true for quarters after the workshop date.",
    {"quarter_key": "Quarter primary key, e.g. 2025Q3.",
     "year": "Calendar year.",
     "q": "Quarter number 1–4.",
     "start_date": "First date of the quarter.",
     "end_date": "Last date of the quarter.",
     "is_future": "True if the quarter starts after today."})

write_table(demand, "fact_demand_forecast",
    "Rolling demand forecast. Each row: forecast made in forecast_quarter for delivery in target_quarter.",
    {"forecast_id": "PK.",
     "forecast_quarter": "Quarter when the forecast was made.",
     "target_quarter": "Quarter the forecast is for (delivery quarter).",
     "product_id": "FK to dim_product.",
     "customer_id": "FK to dim_customer.",
     "forecast_units": "Forecast units demanded.",
     "forecast_revenue_usd": "Forecast revenue in USD.",
     "confidence": "Forecaster confidence 0.0–1.0."})

write_table(orders, "fact_orders",
    "Customer purchase orders. fulfilled_units < ordered_units indicates unfulfilled demand.",
    {"order_id": "PK.",
     "order_date": "Date the order was placed.",
     "target_quarter": "Requested delivery quarter.",
     "product_id": "FK to dim_product.",
     "customer_id": "FK to dim_customer.",
     "ordered_units": "Customer requested units.",
     "fulfilled_units": "Units actually shipped (<= ordered_units).",
     "order_status": "open, partial, fulfilled, cancelled.",
     "revenue_usd": "Revenue from fulfilled units."})

write_table(supply, "fact_supply_plan",
    "Planned supply by product, fab and quarter. Front-end fabs have wafer starts; back-end have assembled units.",
    {"supply_plan_id": "PK.",
     "target_quarter": "Quarter supply is planned for.",
     "product_id": "FK to dim_product.",
     "fab_id": "FK to dim_fab.",
     "planned_wafer_starts": "Wafer starts planned (front-end only, 0 for back-end).",
     "planned_die_output": "Die out planned at probe.",
     "planned_units_assembled": "Units planned through assembly/test (back-end only)."})

write_table(yields, "fact_yield",
    "Yield and bin distribution per lot, with the forecast values for that lot. Use to compute yield/binning variance vs forecast.",
    {"lot_id": "PK.",
     "lot_close_date": "Date the lot finished test.",
     "target_quarter": "Quarter the lot's output ships against.",
     "product_id": "FK to dim_product.",
     "fab_id": "FK to dim_fab.",
     "wafers_in": "Wafers started in the lot.",
     "die_per_wafer": "Gross die per wafer.",
     "die_pass": "Die that passed probe.",
     "die_fail": "Die that failed probe.",
     "yield_pct": "Actual yield %.",
     "bin_a_units": "Units sorted to bin A (premium).",
     "bin_b_units": "Units sorted to bin B (standard).",
     "bin_c_units": "Units sorted to bin C (value).",
     "forecast_yield_pct": "Forecast yield % for this lot.",
     "forecast_bin_a_share": "Forecast share to bin A (%).",
     "forecast_bin_b_share": "Forecast share to bin B (%).",
     "forecast_bin_c_share": "Forecast share to bin C (%)."})

write_table(capacity, "fact_capacity",
    "Capacity available and loaded by BU/fab/quarter. utilization_pct > 95 means oversubscribed.",
    {"capacity_id": "PK.",
     "target_quarter": "Quarter the capacity applies to.",
     "bu_code": "FK to dim_business_unit.",
     "fab_id": "FK to dim_fab.",
     "capacity_wafer_starts": "Total available wafer starts.",
     "loaded_wafer_starts": "Wafer starts already planned for use.",
     "utilization_pct": "loaded / capacity * 100."})

# COMMAND ----------

# MAGIC %md ## 4. Sanity check — does the data answer our 3 anchor questions?

# COMMAND ----------

print("\n=== Q1: Yield variance vs forecast, by product family ===")
display(spark.sql(f"""
SELECT p.product_family,
       ROUND(AVG(y.yield_pct - y.forecast_yield_pct), 2) AS avg_yield_variance_pp,
       COUNT(*) AS lots
FROM {CATALOG}.{SCHEMA}.fact_yield y
JOIN {CATALOG}.{SCHEMA}.dim_product p USING (product_id)
GROUP BY p.product_family
ORDER BY avg_yield_variance_pp ASC
"""))

# COMMAND ----------

print("\n=== Q2: Unfulfilled demand by segment + product family ===")
display(spark.sql(f"""
SELECT c.customer_segment, p.product_family,
       SUM(o.ordered_units - o.fulfilled_units) AS unfulfilled_units,
       ROUND(100.0 * SUM(o.ordered_units - o.fulfilled_units) / SUM(o.ordered_units), 1) AS unfulfilled_pct
FROM {CATALOG}.{SCHEMA}.fact_orders o
JOIN {CATALOG}.{SCHEMA}.dim_customer c USING (customer_id)
JOIN {CATALOG}.{SCHEMA}.dim_product p USING (product_id)
GROUP BY c.customer_segment, p.product_family
ORDER BY unfulfilled_units DESC
LIMIT 10
"""))

# COMMAND ----------

print("\n=== Q3: BU capacity loading next 4 quarters ===")
display(spark.sql(f"""
SELECT cap.target_quarter, cap.bu_code,
       ROUND(AVG(cap.utilization_pct), 1) AS avg_util_pct
FROM {CATALOG}.{SCHEMA}.fact_capacity cap
JOIN {CATALOG}.{SCHEMA}.dim_quarter q ON q.quarter_key = cap.target_quarter
WHERE q.is_future = true
GROUP BY cap.target_quarter, cap.bu_code
ORDER BY cap.target_quarter, avg_util_pct DESC
"""))

# COMMAND ----------

print("Done. Tables ready in", f"{CATALOG}.{SCHEMA}")
