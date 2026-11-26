# web/export_data.py
"""
Export KK, VE and VEGAS results to web/data.json for the interactive page (web/index.html).

Run from the project root:  python web/export_data.py
KK + VE are solved here (LP, seconds). VEGAS is *not* re-solved: costs are recomputed
from the cached MILP solutions in runs/vegas_lp_arrays_*.npz (saved by 2_model / 4_cases).
"""

import json
import pathlib
import re
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pylib.assumptions import (smr_tech, SMR_DOWNTIME, solar_tech, wind_tech, battery, gas_tech,
                               GRID_TARIFF_BUY, GRID_TARIFF_SELL, grid_connect_annual)
from pylib.model import DatacenterDemand, GridSupply, KKSupply, VESupply
from pylib.ve_dispatch import _dispatch_from_lp

# ── configuration ────────────────────────────────────────────────────────────
YEAR          = 2025
X_VALUES      = [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]
VEGAS_X       = {0.3: 'x30', 0.5: 'x50', 0.7: 'x70', 0.9: 'x90'}   # cached MILP runs
VEGAS_VARIANTS = [                                                 # all at x = 50 %
    ('x50',          'VEGAS, loft på sol og vind'),
    ('x50_solarcap', 'VEGAS, loft på sol'),
    ('x50_windcap',  'VEGAS, loft på vind'),
    ('x50_free',     'VEGAS, uden loft'),
]
STORAGE_HOURS = 4
DEMAND_MW     = 1_000.0
SOLAR_CAP_MW  = 4_955.54   # same denominators as 4_cases.ipynb
WIND_CAP_MW   = 4_878.48
WEEK_H        = 168
OUT           = ROOT / 'web' / 'data.json'


def parts(inv, om, grid, net) -> dict:
    """Annual cost split, M€/yr."""
    p = {'inv': inv / 1e6, 'om': om / 1e6, 'grid': grid / 1e6, 'net': net / 1e6}
    p['total'] = sum(p.values())
    return {k: round(float(v), 2) for k, v in p.items()}


def rounded(d: dict) -> dict:
    """Capacities to whole MW / MWh."""
    return {k: round(float(v)) for k, v in d.items()}


def result_parts(r) -> dict:
    return parts(r.annual_inv_cost, r.annual_om_cost,
                 r.annual_grid_cost - r.annual_export_revenue,
                 r.annual_tariff_cost + r.annual_grid_connect)


def weekly(series: dict) -> dict:
    """Weekly mean MW over 52 full weeks (the last 24 h of the year are dropped)."""
    n = 52 * WEEK_H
    return {k: np.round(np.asarray(v)[:n].reshape(52, WEEK_H).mean(axis=1)).astype(int).tolist()
            for k, v in series.items()}


def vegas_from_npz(path: pathlib.Path, x: float, prices: np.ndarray, wind_cf: np.ndarray) -> dict:
    """Recompute VEGAS annual cost from a cached MILP solution (mirrors VEGasSupply.result)."""
    lp = dict(np.load(path))
    cs, cw, bp, be, cg = (float(lp[k]) for k in ('c_solar', 'c_wind', 'batt_power', 'batt_energy', 'c_gas'))
    gas_var = gas_tech.opex_var * lp['gas_gen'].sum()
    inv = (solar_tech.capex * solar_tech.crf * cs + wind_tech.capex * wind_tech.crf * cw
           + (battery.capex_power * bp + battery.capex_energy * be) * battery.crf
           + gas_tech.capex * gas_tech.crf * cg)
    om = (solar_tech.opex_fixed * cs + wind_tech.opex_fixed * cw + battery.opex_fixed * bp
          + gas_tech.opex_fixed * cg + wind_tech.opex_var * cw * wind_cf.sum() + gas_var)
    grid = (lp['grid_buy'] * prices).sum() - (lp['grid_sell'] * np.maximum(prices, 0.0)).sum()
    net = (GRID_TARIFF_BUY * lp['grid_buy'].sum() + GRID_TARIFF_SELL * lp['grid_sell'].sum()
           + grid_connect_annual((1 - x) * DEMAND_MW))
    d = _dispatch_from_lp(lp, DEMAND_MW)
    return {
        'cost':   parts(inv, om, grid, net),
        'cap':    rounded({'solar': cs, 'wind': cw, 'batt_p': bp, 'batt_e': be, 'gas': cg}),
        'gas_twh': round(float(lp['gas_gen'].sum() / 1e6), 2),
        'weekly': weekly({k: d[k] for k in ('pv', 'wind', 'battery', 'gas', 'grid', 'charge', 'exported')}),
    }


def main() -> None:
    pat      = ROOT / 'variation_patterns'
    solar_cf = np.loadtxt(pat / f'PV_VE_{YEAR}_{YEAR+1}.txt') / SOLAR_CAP_MW
    wind_cf  = np.loadtxt(pat / f'WL_VE_{YEAR}_{YEAR+1}.txt') / WIND_CAP_MW
    prices   = np.loadtxt(pat / f'wp_{YEAR}_{YEAR+1}.txt') / 7.46

    cases = []
    for x in X_VALUES:
        demand = DatacenterDemand(demand_mw=DEMAND_MW, x=x)
        grid   = GridSupply(prices, demand)
        kk = KKSupply(smr_tech, demand, prices, downtime_fraction=SMR_DOWNTIME,
                      buy_tariff=GRID_TARIFF_BUY,
                      grid_connect_annual=grid_connect_annual(demand.demand_mw))
        ve = VESupply(solar_cf, wind_cf, solar_tech, wind_tech, battery, demand,
                      prices=prices, storage_hours=STORAGE_HOURS,
                      buy_tariff=GRID_TARIFF_BUY, sell_tariff=GRID_TARIFF_SELL,
                      grid_connect_annual=grid_connect_annual(demand.grid_cap_mw))
        r_kk, r_ve = kk.result(grid), ve.result(grid)
        d_ve = _dispatch_from_lp(ve.lp_detail(), DEMAND_MW)
        kk_mw = kk.dispatch()

        case = {
            'x':  x,
            'kk': {'cost': result_parts(r_kk),
                   'weekly': weekly({'nuclear': kk_mw, 'grid': DEMAND_MW - kk_mw})},
            've': {'cost': result_parts(r_ve),
                   'cap': rounded({'solar': r_ve.c_solar_mw, 'wind': r_ve.c_wind_mw,
                           'batt_p': r_ve.batt_power_mw, 'batt_e': r_ve.batt_energy_mwh}),
                   'weekly': weekly({k: d_ve[k] for k in ('pv', 'wind', 'battery', 'grid', 'charge', 'exported')})},
            'vegas': None,
        }
        if x in VEGAS_X:
            case['vegas'] = vegas_from_npz(ROOT / 'runs' / f'vegas_lp_arrays_{VEGAS_X[x]}.npz', x, prices, wind_cf)
        cases.append(case)
        vg = f"{case['vegas']['cost']['total']:7.1f}" if case['vegas'] else '      –'
        print(f"x={x:.0%}  KK {case['kk']['cost']['total']:7.1f}  VE {case['ve']['cost']['total']:7.1f}  VEGAS {vg} M€/yr")

    variants = []
    for tag, label in VEGAS_VARIANTS:
        v = vegas_from_npz(ROOT / 'runs' / f'vegas_lp_arrays_{tag}.npz', 0.5, prices, wind_cf)
        variants.append({'label': label, 'cost': v['cost'], 'cap': v['cap'], 'gas_twh': v['gas_twh']})

    # indented for readability, but each list of numbers kept on one line
    text = json.dumps({'year': YEAR, 'cases': cases, 'variants': variants}, indent=2, ensure_ascii=False)
    text = re.sub(r'\[\s+([-\d.,\s]+?)\s+\]', lambda m: '[' + re.sub(r',\s+', ', ', m.group(1)) + ']', text)
    OUT.write_text(text, encoding='utf-8')
    print(f'wrote {OUT}  ({OUT.stat().st_size/1e3:.0f} kB)')


if __name__ == '__main__':
    main()
