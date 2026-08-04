# KK Datacenter — On-site power sourcing model

Developed by Linus Lindquist for [Erhvervslivets Tænketank](https://www.etank.dk) as part of Kernekraftprojektet.

A 1 GW datacenter must source a legally mandated fraction of its load from on-site generation. The model compares three technologies on annualised cost: a small modular nuclear reactor (KK) that delivers constant output interrupted by a planned annual maintenance window; a solar-wind-battery portfolio (VE) that dispatches optimally against hourly spot prices; and a VE-plus-gas-turbine variant (VEGAS) where the gas plant fires during Dunkelflaute when VE and battery fall short. The comparison is run across multiple years and on-site fractions.

## Data sources

| Source | Content | Files |
|--------|---------|-------|
| [Energi Data Service](https://www.energidataservice.dk) | Hourly DK weighted-average spot price (DKK/MWh) | `variation_patterns/wp_{Y}_{Y+1}.txt` |
| Energi Data Service | Hourly Danish solar fleet production (MWh/h) | `variation_patterns/PV_VE_{Y}_{Y+1}.txt` |
| Energi Data Service | Hourly Danish onshore wind fleet production (MWh/h) | `variation_patterns/WL_VE_{Y}_{Y+1}.txt` |
| DEA Technology Data 2030 | Capital and O&M cost assumptions for solar, wind, battery, and SMR | `assumptions.py` |

Raw production series are divided by fleet capacity to obtain hourly capacity factors. Spot prices are converted from DKK to EUR at 7.46. Data is available for 2022–2025.

## Repository structure

```
KK_datacentre/
├── lp_model.tex          # Full LP documentation: variables, objective, constraints, economic intuition
│
├── pylib/
│   ├── model.py          # Core model: DatacenterDemand, GridSupply, KKSupply, VESupply, VEGasSupply, DatacenterModel
│   ├── assumptions.py    # All cost and technical parameters — import from here, never hardcode
│   ├── setup.py          # Notebook preamble: autoreload, AEJ style, standard imports + mdates
│   └── ve_dispatch.py    # Dispatch detail, aggregation, and plotting
│                         # (DISPATCH_COLORS, MAANED_DK, MAANED_EN, plot_dispatch, plot_battery, fig_title)
│
├── 1_input.ipynb         # Fetches and saves variation pattern files via ET-eds-api
├── 2_model.ipynb         # Builds and runs the model, prints results, saves VE solution
├── 3_time_series.ipynb   # Time series figures: VE dispatch/battery, KK profile, curtailment
├── 4_cases.ipynb         # Multi-x KK/VE/VEGAS results and capacity tables
│
├── variation_patterns/   # 8760-row input files (one value per line, dot-decimal)
├── runs/
│   ├── ve_solution.json      # Cached VE optimal capacities (c_solar, c_wind, batt_power, batt_energy)
│   ├── ve_lp_arrays.npz      # Cached VE LP dispatch arrays (binary)
│   ├── vegas_lp_arrays.npz   # Cached VEGAS LP capacities + MILP dispatch arrays (binary)
│   └── lp_arrays/            # All key VE model time series as plain-text txt files (one value per line):
│                         # charge, discharge, soc, grid_buy, grid_sell, curtail, curtail_pv,
│                         # curtail_wl, cfe_excess, pv_gen, wl_gen
└── figures/              # Output figures
```

## The operator problems

### KK

The KK operator installs 1,000 MW and runs at full output for 90% of the year. The remaining 10% (876 hours) is a contiguous planned maintenance window, placed tactically at the cheapest consecutive hours in the price series to minimise grid purchase cost during downtime. During the outage the datacenter imports the full 1,000 MW from the grid; the hourly on-site fraction requirement is waived for planned maintenance.

Total KK cost has three components: (1) annualised reactor capex and O&M (~31 €/MWh variable, 60-year lifetime); (2) spot cost of grid imports during the 876-hour outage plus an 8.7 øre/kWh consumption tariff; (3) annualised grid connection fee (tilslutningsbidrag, treated as a perpetuity).

### VE

The VE operator faces a harder problem. Solar and wind are intermittent, the battery has limited storage, and the on-site floor must be met every hour. The operator chooses how much solar, wind, and battery power to install, then dispatches them optimally against hourly spot prices.

The entire problem — capacities and all 8,760-hour dispatch decisions — is solved as a single linear programme (HiGHS via `scipy.optimize.linprog`). The battery is fully bidirectional: it charges from VE surplus or cheap grid electricity and discharges to the datacenter or the grid. Battery round-trip efficiency is modelled at the DC cell level: charge efficiency 98%, discharge efficiency 97% (DEA 2030). The on-site fraction requirement is enforced hourly. Grid purchases carry an 8.7 øre/kWh consumption tariff; grid sales carry a 1.15 øre/kWh production tariff; both enter the LP objective so the optimiser internalises them.

The SOC recurrence uses a cyclic L matrix so that the start-of-year battery state equals the end-of-year state, removing the arbitrary assumption that the battery begins empty.

Surplus VE is tracked separately as solar curtailment and wind curtailment. Wind carries a 1.98 €/MWh variable O&M on dispatched output, so curtailing wind saves money; the LP therefore always curtails wind before solar — this is an outcome of the cost structure, not a rule imposed externally.

Additional fixed costs: solar land rent (≈ 480 €/MW/yr), grid connection fee (tilslutningsbidrag, scales with `(1−x)·P`, perpetuity).

At low `x` the VE optimum involves a large solar overbuild that generates substantial export revenue, making VE cheaper than KK. At high `x` the on-site floor tightens, the export cap shrinks, and KK's stable output becomes the cheaper option.

Solar land use: 1 ha/MW (10 km²/GW), at a land rent of 3,581 DKK/ha/yr ≈ 480 €/MW/yr. The `max_solar_mw` and `max_wind_mw` constructor parameters cap installed capacities, enabling area-constraint and grid-connection sensitivity analysis.

### VEGAS

VEGAS adds a gas turbine (CCGT, green gas) as a fourth on-site technology alongside VE's solar, wind, and battery. The gas plant is last in the merit order at roughly 115 €/MWh variable cost (green gas at 100 DKK/GJ, 45% effective efficiency including startup losses, plus a 25 DKK/MWh tariff). It fires only during Dunkelflaute — winter periods when VE and battery combined cannot meet the hourly CFE floor.

The solve is a single joint MILP. All capacities (solar, wind, battery, gas — four variables at fixed battery duration) and all 8,760-hour dispatch decisions are optimised simultaneously. Gas must satisfy a 40% minimum stable load — the turbine either runs at ≥ 40% of rated capacity or not at all. This non-convex constraint involves the bilinear product `c_gas × on[t]`, which is linearised exactly via McCormick envelopes: an auxiliary `w[t] = c_gas × on[t]` is introduced with three inequalities per hour. Solved by HiGHS via `scipy.optimize.milp`.

When solar and wind are capped via `max_solar_mw` and `max_wind_mw`, those capacity variables are fixed at their bounds (lb = ub = cap). HiGHS presolve eliminates them before branch-and-bound begins, tightening the LP relaxation at every node. The solver stops at `mip_rel_gap = 0.10`; the actual optimality gap at termination is typically well under 1% — within the 10–20% uncertainty of the underlying cost assumptions. With both caps set, the full 8,760-hour MILP solves in approximately 8–9 minutes on a single thread.

## How to run

All notebooks open with:

```python
from pylib.setup import *
setup_notebook()
```

Run in order:

1. `1_input.ipynb` — fetches variation patterns from Energi Data Service and writes them to `variation_patterns/`. Requires internet access and the `ET-eds-api` package.
2. `2_model.ipynb` — loads inputs, runs KK, VE (LP), and VEGAS (joint MILP), prints the three-way cost comparison, and saves solutions to `runs/`. VE solves in seconds; VEGAS solves in approximately 8–9 minutes (with VE caps set and `mip_rel_gap = 0.10`).
3. `3_time_series.ipynb` — loads the cached solution and produces dispatch and battery figures for VE, the KK hourly profile showing the planned outage window, and a weekly curtailment plot split by wind and solar.
4. `4_cases.ipynb` — runs KK, VE, and VEGAS across on-site fractions (30/50/70/90 %) for a chosen year and prints the cost and capacity results tables.

To change the on-site fraction or battery duration, edit `x` and `storage_hours` in `2_model.ipynb` and `4_cases.ipynb`. All cost assumptions are in `assumptions.py`.
