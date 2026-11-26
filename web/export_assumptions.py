# web/export_assumptions.py
"""
Export the model's assumptions from pylib/assumptions.py to web/assumptions.json
for the "Antagelser" tab in web/index.html. Instant: no model runs.

Run from the project root:  python web/export_assumptions.py
"""

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pylib.assumptions as A

OUT = ROOT / 'web' / 'assumptions.json'


def row(label: str, value: float, unit: str, source: str = '', dec: int = 0) -> dict:
    return {'label': label, 'value': round(float(value), dec), 'dec': dec, 'unit': unit, 'source': source}


def annuity(tech) -> dict:
    """Capex as an annual payment (capex × CRF), €/MW/yr."""
    return row('Kapitalomkostning pr. år', tech.capex * tech.crf, '€/MW/år', 'kapital × CRF')


def main() -> None:
    gas_fuel = A.GAS_PRICE_DKK_GJ * 3.6 / A.DKK_EUR / A.GAS_EFFICIENCY
    groups = [
        {'key': 'kk', 'title': 'Kernekraft (SMR)', 'color': '#4472C4', 'rows': [
            row('Investering', A.smr_tech.capex / 1e6, 'mio. €/MW', 'ET', 1),
            annuity(A.smr_tech),
            row('Variabel omkostning i alt', A.smr_tech.opex_var, '€/MWh', 'ET', 2),
            row('  heraf brændsel', A._smr_opex_var_fuel, '€/MWh', 'ET', 2),
            row('  heraf drift og vedligehold', A._smr_opex_var_om, '€/MWh', 'ET', 2),
            row('  heraf tillæg (1 øre/kWh)', A._smr_opex_var_extra, '€/MWh', 'ET', 2),
            row('Levetid', A.smr_tech.lifetime, 'år', 'FOA'),
            row('Planlagt vedligehold', A.SMR_DOWNTIME * 100, '% af året', 'ET'),
        ]},
        {'key': 'pv', 'title': 'Solceller', 'color': '#F2C94C', 'rows': [
            row('Investering', A.solar_tech.capex / 1e3, 't€/MW', 'DEA 2030'),
            annuity(A.solar_tech),
            row('Fast drift inkl. jordleje', A.solar_tech.opex_fixed, '€/MW/år', 'DEA 2030'),
            row('Arealbehov', A.SOLAR_LAND_HA_PER_MW, 'ha/MW', 'ET', 1),
            row('Levetid', A.solar_tech.lifetime, 'år', 'DEA 2030'),
        ]},
        {'key': 'wind', 'title': 'Landvind', 'color': '#5B9BD5', 'rows': [
            row('Investering', A.wind_tech.capex / 1e3, 't€/MW', 'DEA 2030'),
            annuity(A.wind_tech),
            row('Fast drift', A.wind_tech.opex_fixed, '€/MW/år', 'DEA 2030'),
            row('Variabel drift', A.wind_tech.opex_var, '€/MWh', 'DEA 2030', 2),
            row('Levetid', A.wind_tech.lifetime, 'år', 'DEA 2030'),
        ]},
        {'key': 'batt', 'title': 'Batteri', 'color': '#C0504D', 'rows': [
            row('Investering, effekt', A.battery.capex_power / 1e3, 't€/MW', 'DEA 2030'),
            row('Investering, lager', A.battery.capex_energy / 1e3, 't€/MWh', 'DEA 2030'),
            row('Fast drift', A.battery.opex_fixed, '€/MW/år', 'DEA 2030'),
            row('Virkningsgrad, opladning', A.battery.eta_charge * 100, '%', 'DEA 2030'),
            row('Virkningsgrad, afladning', A.battery.eta_discharge * 100, '%', 'DEA 2030'),
            row('Lagervarighed', 4, 'timer', 'modelvalg'),
            row('Levetid', A.battery.lifetime, 'år', 'DEA 2030'),
        ]},
        {'key': 'gas', 'title': 'Gasturbine (CCGT)', 'color': '#70AD47', 'rows': [
            row('Investering', A.gas_tech.capex / 1e3, 't€/MW', 'DEA 2030'),
            annuity(A.gas_tech),
            row('Fast drift', A.gas_tech.opex_fixed, '€/MW/år', 'DEA 2030'),
            row('Variabel omkostning i alt', A.gas_tech.opex_var, '€/MWh', 'beregnet', 1),
            row('  heraf grøn gas', gas_fuel, '€/MWh', 'ET', 1),
            row('Gaspris', A.GAS_PRICE_DKK_GJ, 'kr./GJ', 'ET'),
            row('Effektiv virkningsgrad', A.GAS_EFFICIENCY * 100, '%', 'ET (DEA: 58 %)'),
            row('Minimumslast', A.GAS_MIN_LOAD * 100, '% af kapacitet', 'DEA 2030'),
            row('Levetid', A.gas_tech.lifetime, 'år', 'DEA 2030'),
        ]},
        {'key': 'grid', 'title': 'Elnet og marked', 'color': '#8C7B72', 'rows': [
            row('Forbrugstarif', A.GRID_TARIFF_BUY, '€/MWh', '8,7 øre/kWh', 2),
            row('Produktionstarif', A.GRID_TARIFF_SELL, '€/MWh', '1,15 øre/kWh', 2),
            row('Tilslutningsbidrag, fast', A.GRID_CONNECT_FIXED_DKK / 1e6, 'mio. kr.', 'Energinet', 1),
            row('Tilslutningsbidrag, variabelt', A.GRID_CONNECT_VAR_DKK_MW / 1e6, 'mio. kr./MW', 'Energinet', 3),
            row('Valutakurs', A.DKK_EUR, 'kr./€', '', 2),
        ]},
    ]
    key = [
        {'label': 'Diskonteringsrente', 'value': f'{A.DISCOUNT_RATE*100:.0f} %',
         'text': 'Al kapital annualiseres med samme rente. En højere rente rammer de kapitaltunge teknologier mest, især KK.'},
        {'label': 'Timebaseret krav', 'value': 'hver time',
         'text': 'Andelen x skal produceres på stedet i hver eneste time, ikke kun i gennemsnit over året. Det er det, der gør lager og overkapacitet dyrt for VE.'},
        {'label': 'SMR-investering', 'value': f'{A.smr_tech.capex/1e6:.0f} mio. €/MW',
         'text': 'Den største enkeltpost i KK-regnestykket. Erfaringer med de første SMR-anlæg er stadig begrænsede.'},
        {'label': 'Grøn gas', 'value': f'{A.GAS_PRICE_DKK_GJ:.0f} kr./GJ',
         'text': f'Med {A.GAS_EFFICIENCY*100:.0f} % virkningsgrad giver det omkring {A.gas_tech.opex_var:.0f} €/MWh el, så gassen kun bruges, når intet andet kan.'},
        {'label': 'Vedligehold af reaktor', 'value': f'{A.SMR_DOWNTIME*8760:.0f} timer',
         'text': 'Lægges i årets billigste sammenhængende periode. I den periode købes alt fra nettet, og kravet om egenproduktion gælder ikke.'},
        {'label': 'Datacenter', 'value': '1.000 MW',
         'text': 'Konstant forbrug alle 8.760 timer. Køb og salg på nettet er begrænset til (1 − x) × 1.000 MW i hver time.'},
    ]
    OUT.write_text(json.dumps({'key': key, 'groups': groups}, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f'wrote {OUT}')


if __name__ == '__main__':
    main()
