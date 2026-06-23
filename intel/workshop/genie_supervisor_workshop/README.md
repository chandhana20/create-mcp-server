# Genie + Supervisor Workshop (Customer Template)

End-to-end programmatic Genie + Multi-Agent Supervisor workshop, deployable as a Databricks Asset Bundle. Built on a synthetic Corp Planning dataset (yield/capacity/demand/orders) but designed to be re-pointed at any customer's own UC schema by changing the bundle variables.

## What this template covers

1. Programmatically create two Genie spaces (Supply, Demand)
2. Author UC Metric Views as the business-semantics layer
3. Run a 15-question benchmark with deterministic + LLM scorers, tracked in MLflow
4. Iterate: tighten comments, add sample queries, instructions, knowledge store entries — and quantify the lift
5. Wrap both Genies in a Multi-Agent Supervisor (Agent Bricks)
6. Publish to Databricks One for business users
7. Scale to 5,000+ users (rollout playbook)
8. Reference the open-source Genie Workbench app

## Reusing for a different customer

To re-point this template:

1. Edit `databricks.yml` variables: `catalog`, `schema`, `supply_space_name`, `demand_space_name`, `supervisor_name`, `business_users_group`.
2. Edit `notebooks/01_business_semantics_metric_views.py` — replace metric view definitions with the customer's own KPIs.
3. Edit `benchmark/benchmark_questions.json` — swap in 15 questions over the customer's data, with `ground_truth_sql` for each.
4. Edit `notebooks/02_*` and `03_*` description blocks — these encode the per-domain CONVENTIONS (filter conventions, BU mapping, etc.).
5. Edit `notebooks/06_supervisor_two_genies.py` agent descriptions / examples.

The default config in this repo points at `main.intel_corp_planning_chp` — the workshop demo schema in `e2-demo-west`. That's the only customer-specific thing baked into the defaults; everything else is parameterized.

## Workspace targets
- **Default deploy host:** `https://e2-demo-west.cloud.databricks.com`
- **Default deploy path:** `/Workspace/Users/<you>/genie_workshop/`

## Notebooks

| # | Notebook | Purpose |
|---|---|---|
| 00 | `00_setup_and_inventory` | Auth, list tables, profile, pick starter set per Genie best-practice. |
| 01 | `01_business_semantics_metric_views` | UC Metric Views + table/column COMMENTs for Corp Planning KPIs. |
| 02 | `02_create_genie_supply` | Genie Space "Supply" — fab/yield/capacity. |
| 03 | `03_create_genie_demand` | Genie Space "Demand" — orders/forecast/customers. |
| 04 | `04_benchmark_harness` | 15 anchor questions via Conversation API + MLflow scoring. |
| 05 | `05_iterate_genie_loop` | Apply best-practices, re-run benchmark, show MLflow lift. |
| 06 | `06_supervisor_two_genies` | Agent Bricks Multi-Agent Supervisor wrapping both Genies. |
| 07 | `07_databricks_one_workflow` | Publish Supervisor + Genies to Databricks One. |
| 08 | `08_scale_to_5k_users` | Rollout playbook: groups, warehouse sizing, quotas, monitoring. |
| 09 | `09_genie_workbench_intro` | Live-demo reference for the open-source Workbench app. |

## Deploy

```bash
# 1. Authenticate
databricks auth login --profile e2-demo-west

# 2. Validate + deploy
databricks bundle validate
databricks bundle deploy --target e2-demo-west

# 3. Run the end-to-end job (00 -> 07)
databricks bundle run genie_workshop_e2e --target e2-demo-west
```

## Live walk-through order
00 → 01 → 02 → 03 → 04 → 05 → 06 → 07 → 09 → 08

## Reference docs
- https://docs.databricks.com/aws/en/genie/best-practices
- https://docs.databricks.com/aws/en/genie/knowledge-store
- https://docs.databricks.com/aws/en/genie/conversation-api
- https://docs.databricks.com/aws/en/business-semantics/
- https://github.com/databricks-solutions/databricks-genie-workbench
