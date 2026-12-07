# Helios | Optical signals for power-market research

Helios is a dual-LED photometer and quantitative electricity-market research prototype. It explores whether local optical measurements can add information to solar generation forecasts and eventually to day-ahead versus real-time power price forecasts.

## Measured data
On 7 December 2026 in Toronto, the instrument recorded 3,533 paired ten-second averaged voltages, including 18 final covered readings. Blue LED on A0, red on A1. The approximate clock anchor is 07:23 EST; raw Arduino elapsed time is retained. The amplifier was not successfully validated, so data were acquired directly from the photovoltaic LEDs. Voltages are not calibrated irradiance; the covered readings were elevated and variable. No market prices or generation labels are included.

## Reproduce
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python helios.py analyze
python helios.py scenario
python -m unittest discover -s tests -v
```

The Arduino acquisition reproduction is in `firmware/Helios/Helios.ino`. The raw log is in `data/daylight_data.txt`. The analysis produces observations, trailing optical features, summary statistics and plots in `outputs/`. The scenario command generates explicitly hypothetical supply-stack sensitivity, not actual market prices or returns.

## Power-market research
Inspired by [Power 2026](https://power2026.ai/), the hypothesis is that solar forecast shortfalls can increase residual demand and move the marginal supply offer up the merit order, all else equal. Network constraints, outages, imports, storage, commitment and demand errors can change or reverse this relationship. The supply stack in this project is fictional, not fitted to Ontario.

Future work should join regional generation, weather forecast vintages, demand and same-zone settlement prices from [IESO market data](https://www.ieso.ca/en/Market-Data) and [Ontario market prices](https://www.ieso.ca/en/Power-Data/Price-Overview/Ontario-Market-Prices). A day-ahead virtual purchase has positive exposure to RT minus DA; a virtual sale has opposite exposure. Forecasts must be available before the applicable gate closure. Same-day optical observations cannot retrospectively inform prior-day bids.

### Paper-settlement evaluation
`python helios.py evaluate --input forecasts.csv --out paper_results`

Required columns: delivery_start, gate_close, issued_at (timezone-qualified ISO 8601), da_cad_mwh, rt_cad_mwh, forecast_spread, baseline_spread (CAD/MWh). Each row is a unique delivery hour in one virtual zone; RT must be aggregated to the applicable settlement interval. The evaluator compares forecasts with a baseline and computes hypothetical spread settlements net of assumed costs, assuming cleared quantities. It does not model bid acceptance, collateral or all market fees. Walk-forward out-of-sample research with real vintage-aligned data remains necessary.

No validated trading edge, live trades or profitability is claimed. The one-day optical data establish acquisition and qualitative monitoring only. Course materials and the student report are excluded.

## Backtest research update

Run `python backtest.py optical` for a real chronological holdout: ridge MAE 0.125 V vs persistence 0.105 V at 5 minutes; 0.191 V vs 0.176 V at 15 minutes. Ridge underperforms. This forecasts local photovoltage, not electricity prices. `python backtest.py market --prices prices.csv --forecasts forecasts.csv` implements daily expanding-window spread forecasts using pre-gate forecast vintages and a non-solar baseline. Historical market inputs have not been retrieved, and market performance is unmeasured. See [data contract and protocol](docs/market_data.md).

## Download and benchmark actual market prices

Use [Actions → IESO price research](https://github.com/khushalr/helios/actions/workflows/ieso-research.yml) → **Run workflow**, or run locally:

```bash
pip install -r requirements-market.txt
python ieso_prices.py --start 2026-11-01 --end 2026-12-01
```

The open-source [gridstatus IESO client](https://opensource.gridstatus.io/en/latest/autoapi/gridstatus/ieso/) obtains actual archived virtual-zonal prices. The downloader retains raw reports as parsed CSVs, selects the Toronto virtual zone, validates unique aligned timestamps and requires twelve complete 5-minute RT intervals per DA delivery hour. A seasonal spread median uses only previously delivered hours after an assumed three-day label delay; it is compared against a zero-spread/no-trade baseline. The archive values may include revisions, so this is **not a fully vintage-verified backtest**. Settlement assumes cleared quantities and illustrative fees, not live execution. No photometer or solar forecast is used in this price-only benchmark. A manual GitHub Actions run can retrieve and evaluate data in a network-enabled runner and save coverage, raw prices, predictions, and metrics as a downloadable artifact. The live retrieval and new benchmark are not yet validated end-to-end.

### First historical price benchmark — November 2026

[Completed workflow #1](https://github.com/khushalr/helios/actions/runs/47939969572), run 7 December 2026. Seasonal price-only spread median: MAE 18.8995 CAD/MWh versus zero-spread baseline 17.8945 CAD/MWh. Hypothetical net P&L -262.4425 CAD on 202 traded hours at 1 MWh each, maximum drawdown 674.5625 CAD. Gross P&L before assumed 2 CAD/MWh costs: 141.5575 CAD. The strategy underperformed the baseline; this is not evidence of a validated trading edge. All bids assumed cleared; historical labels subject to an assumed three-day delay, no publication-vintage verification, and no solar or optical features. [Run artifact](https://github.com/khushalr/helios/actions/runs/47939969572/artifacts/16113447210) contains the raw parsed price data and outputs, subject to artifact retention. Next: acquire pre-gate renewable and demand forecast vintages and evaluate their incremental value on separate chronological periods.
