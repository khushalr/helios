# Market data contract and research protocol

## Official data sources

- [IESO data directory](https://www.ieso.ca/en/power-data/data-directory)
- [Day-ahead virtual zonal price archive](https://reports-public.ieso.ca/public/DAHourlyZonal/?C=N%3BO%3DD)
- [Real-time virtual zonal energy price archive](https://reports-public.ieso.ca/public/RealtimeZonalEnergyPrices/)
- [Variable generation forecast vintage archive](https://reports-public.ieso.ca/public/VGForecastSummary/)
- [Generator output and capability archive](https://reports-public.ieso.ca/public/GenOutputCapability/)
- [IESO virtual settlement overview](https://www.ieso.ca/en/Power-Data/Price-Overview/Ontario-Market-Prices)

The archive listings and descriptions were identified, but the underlying historical XML data could not be retrieved in the development environment. No historical market backtest is reported. Native XML-to-CSV extraction has not been implemented or validated. The following normalized CSV contract is the ingestion boundary.

## Normalized inputs (no sample market data supplied)

prices.csv:
delivery_start,label_available_at,da_cad_mwh,rt_cad_mwh,actual_solar_mw

forecasts.csv:
delivery_start,published_at,solar_forecast_mw,wind_forecast_mw,demand_forecast_mw

All timestamps must include offsets. One price row per hour in the Toronto virtual zone; never mix Ontario zonal price and virtual zone price. Convert IESO hour ending to hour starting in fixed EST. Real-time hourly settlement must be calculated according to applicable IESO rules; ensure all required intervals are present. Use matching solar forecast and actual generation populations (do not mix embedded plus grid-connected forecasts with grid-only realized generation). label_available_at must reflect when the complete price and generation label actually became available, including any revision lag. published_at is the latest publication time among the constituent forecast features; do not assume the delivery timestamp is the publication timestamp. Preserve all forecast vintages and source provenance. Demand forecasts must also come from an actually pre-gate published forecast; post-clearing DAM demand is not allowed.

The research cutoff is 09:55 Eastern Prevailing Time on the prior calendar day, five minutes before the standard 10:00 EPT submission deadline. It intentionally ignores exceptional deadline extensions. The model selects the latest vintage available by this cutoff, then fits only on earlier delivery dates whose labels were available before the cutoff. Both model and baseline use identical test rows; ridge penalties fixed at 10, minimum training days 14, no tuning on holdout. The solar-augmented model includes solar forecast and forecast net load; the baseline excludes both. Actual generation is used only for forecast-error diagnostics, not as a feature. Compare MAE and hypothetical net settlements; 1 MWh assumed cleared, 5 CAD/MWh threshold, 2 CAD/MWh assumed costs, not actual fees. Bid acceptance, collateral, uplift and risk limits are not simulated. A positive RT minus DA spread is a virtual purchase payoff before costs. No investment or trading recommendation.

```bash
python backtest.py market --prices prices.csv --forecasts forecasts.csv --out outputs/market
```

For a first study, collect 30 consecutive days with complete vintages and settlement labels, then expand the sample substantially before interpreting performance. A day-ahead forecast cannot use delivery-day photometer observations; a separately designed same-day nowcast study may use the instrument prospectively, but it is not a day-ahead bidding strategy.

## Genuine optical holdout (not market trading)

`python backtest.py optical` uses the first half of the 3,515 uncovered observations for training and the second half for testing, purging training labels that cross the split. A ridge model uses both channels, trailing 5-minute averages and 5-minute lags to predict blue photovoltage. The baseline is current blue voltage. One day, overlapping windows, no independent-day generalization.

| Horizon | Test pairs | Ridge MAE (V) | Persistence MAE (V) |
|---|---:|---:|---:|
| 5 min | 1728 | 0.124614 | 0.104736 |
| 15 min | 1668 | 0.191337 | 0.176056 |

The ridge model underperforms persistence at both horizons. This establishes a reproducible negative result on actual measurements, not a validated trading signal.
