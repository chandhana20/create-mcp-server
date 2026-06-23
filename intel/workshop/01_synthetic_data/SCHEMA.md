# Intel Corp Planning — Synthetic Dataset Schema

A simplified but realistic semiconductor supply/demand planning dataset, designed to answer the **3 anchor benchmark questions** from the agenda:

1. *Which products are experiencing the largest yield or binning variances from forecast?*
2. *Which customer segments or products have the highest unfulfilled demand?*
3. *What demand signals are we seeing for the next 2–4 quarters — trends, and how is this reflected in capacity loading by BU over time?*

Tables sit in **`workshop.corp_planning`**.

## Dimensions

### `dim_business_unit`
| col | type | example |
|---|---|---|
| bu_code | STRING | CCG, DCAI, NEX, FOUNDRY, MOBILEYE |
| bu_name | STRING | Client Computing Group |

### `dim_product`
| col | type | example | notes |
|---|---|---|---|
| product_id | STRING | PROD-CCG-0001 | PK |
| sku | STRING | CORE-ULTRA-7-265K | |
| product_family | STRING | Core Ultra, Xeon, Gaudi, Atom, Mobileye EyeQ | |
| bu_code | STRING | CCG | FK to dim_business_unit |
| process_node_nm | INT | 18, 20, 24 | |
| target_bin | STRING | A, B, C | premium / standard / value |
| launch_quarter | STRING | 2024Q3 | |

### `dim_customer`
| col | type | example |
|---|---|---|
| customer_id | STRING | CUST-0042 |
| customer_name | STRING | Acme OEM |
| customer_segment | STRING | Hyperscaler, OEM, Channel, Auto OEM, Government |
| region | STRING | NA, EMEA, APAC, China |

### `dim_fab`
| col | type | example |
|---|---|---|
| fab_id | STRING | FAB-AZ-01 |
| fab_name | STRING | Ocotillo Fab 42 |
| location | STRING | Arizona / Oregon / Ireland / Israel |
| fab_type | STRING | front_end, back_end (assembly/test) |

### `dim_quarter`
| col | type | example |
|---|---|---|
| quarter_key | STRING | 2025Q1 |
| year | INT | 2025 |
| q | INT | 1 |
| start_date | DATE | 2025-01-01 |
| end_date | DATE | 2025-03-31 |
| is_future | BOOLEAN | computed at generation time |

## Facts

### `fact_demand_forecast`
Rolling forecast: forecast made *in* `forecast_quarter` *for* `target_quarter`.
| col | type | notes |
|---|---|---|
| forecast_id | STRING | PK |
| forecast_quarter | STRING | when the forecast was made |
| target_quarter | STRING | the quarter being forecast |
| product_id | STRING | |
| customer_id | STRING | |
| forecast_units | BIGINT | |
| forecast_revenue_usd | DECIMAL(18,2) | |
| confidence | DECIMAL(3,2) | 0.0–1.0 |

### `fact_orders`
Customer purchase orders (committed demand).
| col | type | notes |
|---|---|---|
| order_id | STRING | PK |
| order_date | DATE | |
| target_quarter | STRING | quarter the customer wants delivery |
| product_id | STRING | |
| customer_id | STRING | |
| ordered_units | BIGINT | |
| fulfilled_units | BIGINT | ≤ ordered_units (gap = unfulfilled demand) |
| order_status | STRING | open, partial, fulfilled, cancelled |
| revenue_usd | DECIMAL(18,2) | |

### `fact_supply_plan`
Planned supply by SKU/fab/quarter.
| col | type | notes |
|---|---|---|
| supply_plan_id | STRING | PK |
| target_quarter | STRING | |
| product_id | STRING | |
| fab_id | STRING | |
| planned_wafer_starts | INT | front-end fabs only |
| planned_die_output | BIGINT | |
| planned_units_assembled | BIGINT | back-end / packaging |

### `fact_yield`
Yield + binning by lot. One lot = group of wafers run together.
| col | type | notes |
|---|---|---|
| lot_id | STRING | PK |
| lot_close_date | DATE | |
| target_quarter | STRING | |
| product_id | STRING | |
| fab_id | STRING | |
| wafers_in | INT | |
| die_per_wafer | INT | |
| die_pass | INT | |
| die_fail | INT | |
| yield_pct | DECIMAL(5,2) | die_pass / (die_per_wafer * wafers_in) |
| bin_a_units | INT | premium parts |
| bin_b_units | INT | standard parts |
| bin_c_units | INT | value parts |
| forecast_yield_pct | DECIMAL(5,2) | what was forecast for this lot |
| forecast_bin_a_share | DECIMAL(5,2) | |
| forecast_bin_b_share | DECIMAL(5,2) | |
| forecast_bin_c_share | DECIMAL(5,2) | |

### `fact_capacity`
Capacity loading by BU/fab/quarter.
| col | type | notes |
|---|---|---|
| capacity_id | STRING | PK |
| target_quarter | STRING | |
| bu_code | STRING | |
| fab_id | STRING | |
| capacity_wafer_starts | INT | total available |
| loaded_wafer_starts | INT | actually planned to use |
| utilization_pct | DECIMAL(5,2) | loaded / capacity |

## Volumes (target)

- ~5 BUs, ~20 customers, ~30 products, ~6 fabs, 16 quarters (2023Q1–2026Q4)
- ~50K orders
- ~30K demand-forecast rows
- ~5K supply-plan rows
- ~10K yield/lot rows
- ~2K capacity rows

Small enough to generate locally + push to UC; rich enough to make Genie sweat on the join logic.

## Why these specific tables

| Benchmark question | Tables that have to join |
|---|---|
| Yield/binning variance vs forecast | `fact_yield` + `dim_product` |
| Unfulfilled demand by segment / product | `fact_orders` + `dim_customer` + `dim_product` |
| Demand signal next 2–4Q + capacity by BU | `fact_demand_forecast` + `fact_capacity` + `dim_quarter` + `dim_business_unit` |

This forces the Genie space to learn the join graph — which is exactly where we want to demonstrate that **metric views + parametric sample queries** beat raw text instructions.
