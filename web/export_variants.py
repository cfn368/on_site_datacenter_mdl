# web/export_variants.py
"""
VEGAS variants (caps on solar / wind) across x, for web/index.html -> web/variants.json.

Run from the project root:  python web/export_variants.py
Solved as an LP with min_load = 0 (no gas minimum-load constraint): seconds per run instead
of minutes for the MILP. The relaxation can only lower cost; the gap to the MILP at x = 50 %
is printed and stored so the page can state it.
"""

import json
import pathlib
import re
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pylib.assumptions import (solar_tech, wind_tech, battery, gas_tech,
                               GRID_TARIFF_BUY, GRID_TARIFF_SELL, grid_connect_annual)
from pylib.model import DatacenterDemand, GridSupply, VEGasSupply

# ── configuration ────────────────────────────────────────────────────────────
YEAR          = 2025
X_VALUES      = [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]
STORAGE_HOURS = 4
DEMAND_MW     = 1_000.0
SOLAR_CAP_MW  = 4_955.54   # same denominators as 4_cases.ipynb
WIND_CAP_MW   = 4_878.48
VARIANTS = [               # (key, label, max_solar_mw, max_wind_mw, cached MILP at x=50)
    ('both',  'Loft på sol og vind', 1_000, 500,  'x50'),
    ('solar', 'Loft på sol',         1_000, None, 'x50_solarcap'),
    ('wind',  'Loft på vind',        None,  500,  'x50_windcap'),
    ('free',  'Uden loft',           None,  None, 'x50_free'),
]
OUT = ROOT / 'web' / 'variants.json'


def main() -> None:
    sys.path.insert(0, str(ROOT / 'web'))
    from export_data import parts, rounded, vegas_from_npz

    pat      = ROOT / 'variation_patterns'
    solar_cf = np.loadtxt(pat / f'PV_VE_{YEAR}_{YEAR+1}.txt') / SOLAR_CAP_MW
    wind_cf  = np.loadtxt(pat / f'WL_VE_{YEAR}_{YEAR+1}.txt') / WIND_CAP_MW
    prices   = np.loadtxt(pat / f'wp_{YEAR}_{YEAR+1}.txt') / 7.46

    out = []
    for key, label, cap_s, cap_w, milp_tag in VARIANTS:
        series = []
        for x in X_VALUES:
            demand = DatacenterDemand(demand_mw=DEMAND_MW, x=x)
            vg = VEGasSupply(solar_cf, wind_cf, solar_tech, wind_tech, battery, gas_tech, demand,
                             prices=prices, storage_hours=STORAGE_HOURS,
                             buy_tariff=GRID_TARIFF_BUY, sell_tariff=GRID_TARIFF_SELL,
                             grid_connect_annual=grid_connect_annual(demand.grid_cap_mw),
                             min_load=0.0, max_solar_mw=cap_s, max_wind_mw=cap_w)
            r = vg.result(GridSupply(prices, demand))
            series.append({
                'x': x,
                'cost': parts(r.annual_inv_cost, r.annual_om_cost,
                              r.annual_grid_cost - r.annual_export_revenue,
                              r.annual_tariff_cost + r.annual_grid_connect),
                'cap': rounded({'solar': r.c_solar_mw, 'wind': r.c_wind_mw, 'batt_p': r.batt_power_mw,
                                'batt_e': r.batt_energy_mwh, 'gas': r.c_gas_mw}),
                'gas_twh': round(float(vg.lp_detail()['gas_gen'].sum() / 1e6), 2),
            })
            print(f'{label:22s} x={x:.0%}  {series[-1]["cost"]["total"]:7.1f} M€/yr')
        milp = vegas_from_npz(ROOT / 'runs' / f'vegas_lp_arrays_{milp_tag}.npz', 0.5, prices, wind_cf)
        lp50 = next(s for s in series if s['x'] == 0.5)['cost']['total']
        gap  = milp['cost']['total'] - lp50
        print(f'{label:22s} MILP−LP at x=50%: {gap:+.1f} M€/yr')
        out.append({'key': key, 'label': label, 'milp_gap_x50': round(gap, 1), 'series': series})

    text = json.dumps({'year': YEAR, 'variants': out}, indent=2, ensure_ascii=False)
    OUT.write_text(text, encoding='utf-8')
    print(f'wrote {OUT}  ({OUT.stat().st_size/1e3:.0f} kB)')


if __name__ == '__main__':
    main()
