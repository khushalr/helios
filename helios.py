"""Experimental photovoltage analysis and hypothetical power pricing."""
import argparse
import json
from pathlib import Path
import re
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent
COLUMNS = ['measurement', 'elapsed_s', 'blue_v', 'red_v', 'samples']
PATTERN = re.compile(r'\s*(\d+),(\d+(?:\.\d+)?),(\d+(?:\.\d+)?),(\d+(?:\.\d+)?),(\d+)\s*')

def load_log(path, start='2026-12-07 07:23:00-05:00', covered=18):
    rows, rejected = [], []
    for line_no, line in enumerate(Path(path).read_text().splitlines(), 1):
        m = PATTERN.fullmatch(line)
        if m:
            i,t,b,r,n = m.groups()
            rows.append((int(i),float(t),float(b),float(r),int(n)))
        elif line.strip():
            rejected.append(line_no)
    d = pd.DataFrame(rows, columns=COLUMNS)
    if len(d) <= covered or covered < 1:
        raise ValueError('Invalid final covered count or empty data')
    if (d.measurement.diff().dropna() != 1).any() or not d.elapsed_s.is_monotonic_increasing:
        raise ValueError('Nonconsecutive sequence or time reset: split sessions first')
    if not d[['blue_v','red_v']].apply(lambda x:x.between(0,5)).all().all():
        raise ValueError('ADC voltage outside nominal range')
    d['timestamp'] = pd.Timestamp(start) + pd.to_timedelta(d.elapsed_s, unit='s')
    d['covered'] = False
    d.loc[d.index[-covered:], 'covered'] = True
    return d, rejected

def analyze(path, out):
    out.mkdir(parents=True, exist_ok=True)
    d, rejected = load_log(path)
    light = d.loc[~d.covered].copy(); dark = d.loc[d.covered]
    for c in ['blue_v','red_v']:
        light[c+'_mean_5m'] = light[c].rolling(30,min_periods=30).mean()
        light[c+'_change_5m'] = light[c].diff(30)
        light[c+'_sd_5m'] = light[c].rolling(30,min_periods=30).std()
    # Post-session correction is retrospective only, not a trading feature.
    for c in ['blue_v','red_v']:
        d[c+'_minus_final_dark'] = d[c] - dark[c].mean()
    d.to_csv(out/'observations.csv',index=False)
    light.to_csv(out/'causal_features.csv',index=False)
    s = {'valid_pairs':len(d),'uncovered_pairs':len(light),'covered_pairs':len(dark),
         'rejected_nonempty_lines':rejected,'elapsed_end_s':float(d.elapsed_s.iloc[-1]),
         'interval_mean_s':float(d.elapsed_s.diff().mean()),'interval_sd_s':float(d.elapsed_s.diff().std()),
         'channel_correlation':float(light.blue_v.corr(light.red_v)),
         'covered_mean_v':dark[['blue_v','red_v']].mean().to_dict(),
         'covered_sd_v':dark[['blue_v','red_v']].std().to_dict(),
         'uncovered_max_v':light[['blue_v','red_v']].max().to_dict()}
    (out/'summary.json').write_text(json.dumps(s,indent=2)+'\n')
    fig,ax=plt.subplots(figsize=(10,4.5))
    for c,label in [('blue_v','Blue LED'),('red_v','Red LED')]:
        ax.plot(light.elapsed_s/3600,light[c],alpha=.25)
        ax.plot(light.elapsed_s/3600,light[c+'_mean_5m'],label=label)
    ax.set(xlabel='Elapsed time (h)',ylabel='Photovoltage (V)',title='Measured directional daylight — Toronto, 7 Dec 2026')
    ax.legend(); ax.grid(alpha=.2); fig.tight_layout(); fig.savefig(out/'daylight.png',dpi=160); plt.close(fig)
    return s

# Fictional supply stack (MW, CAD/MWh), not IESO offers.
STACK = [(500,15),(300,40),(200,80),(150,180)]
def clearing_price(net_load, stack=STACK, scarcity=500):
    if net_load <= 0: return 0.0
    total = 0
    for capacity,price in sorted(stack,key=lambda x:x[1]):
        total += capacity
        if net_load <= total: return float(price)
    return float(scarcity)

def scenario(out):
    """Counterfactual sensitivity, not a backtest."""
    out.mkdir(parents=True,exist_ok=True)
    rows=[]
    for demand in [900,1100,1300]:
        for forecast in [100,200,300]:
            for error in [-100,-50,0,50,100]:
                actual=max(0,forecast+error)
                da=clearing_price(demand-forecast); rt=clearing_price(demand-actual)
                rows.append(dict(scenario_only=True,demand_mw=demand,forecast_solar_mw=forecast,
                                 actual_solar_mw=actual,solar_error_mw=actual-forecast,
                                 illustrative_da_cad_mwh=da,illustrative_rt_cad_mwh=rt,
                                 hypothetical_rt_minus_da=rt-da))
    d=pd.DataFrame(rows);d.to_csv(out/'hypothetical_merit_order.csv',index=False)
    fig,ax=plt.subplots(figsize=(8,4.2)); subset=d[(d.demand_mw==1100)&(d.forecast_solar_mw==200)]
    ax.step(subset.solar_error_mw,subset.hypothetical_rt_minus_da,where='mid',marker='o')
    ax.axhline(0,color='gray',lw=1);ax.set(xlabel='Solar output error (MW)',ylabel='Illustrative RT − DA (CAD/MWh)',title='Hypothetical merit-order sensitivity — not market observations')
    ax.grid(alpha=.2);fig.tight_layout();fig.savefig(out/'hypothetical_spread.png',dpi=160);plt.close(fig)
    return d

def evaluate(path,out,threshold=5.0,fee=2.0,mwh=1.0):
    """Score timestamped external forecasts for one virtual zone; assumes cleared quantities."""
    if min(threshold,fee,mwh)<0: raise ValueError('Nonnegative parameters required')
    d=pd.read_csv(path)
    cols=['delivery_start','gate_close','issued_at','da_cad_mwh','rt_cad_mwh','forecast_spread','baseline_spread']
    if not set(cols)<=set(d): raise ValueError(f'Required columns: {cols}')
    for c in cols[:3]:
        if not d[c].astype(str).str.contains(r'(Z|[+-]\d{2}:\d{2})$',regex=True).all():
            raise ValueError('Use explicit ISO-8601 timezone offsets')
        d[c]=pd.to_datetime(d[c],utc=True,errors='raise')
    if d.empty or d.delivery_start.duplicated().any() or not (d.issued_at<d.gate_close).all() or not (d.gate_close<d.delivery_start).all():
        raise ValueError('Missing rows, duplicate delivery hours or invalid forecast/gate times')
    if not np.isfinite(d[cols[3:]].to_numpy(dtype=float)).all(): raise ValueError('Missing/nonfinite prices or predictions')
    d=d.sort_values('delivery_start').copy();d['actual_spread']=d.rt_cad_mwh-d.da_cad_mwh
    metrics={}
    for name,pred in [('model','forecast_spread'),('baseline','baseline_spread')]:
        d[name+'_position_mwh']=np.where(d[pred]>threshold,mwh,np.where(d[pred]<-threshold,-mwh,0))
        q=d[name+'_position_mwh'];pnl=q*d.actual_spread-abs(q)*fee
        d[name+'_pnl_cad']=pnl
        equity=pnl.cumsum();drawdown=equity-equity.cummax().clip(lower=0)
        metrics[name]={'mae_cad_mwh':float((d[pred]-d.actual_spread).abs().mean()),'net_pnl_cad':float(pnl.sum()),'traded_hours':int((q!=0).sum()),'max_drawdown_cad':float(-drawdown.min())}
    out.mkdir(parents=True,exist_ok=True);d.to_csv(out/'paper_settlements.csv',index=False);(out/'paper_metrics.json').write_text(json.dumps(metrics,indent=2)+'\n')
    return metrics

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=['analyze','scenario','evaluate']);p.add_argument('--input',type=Path);p.add_argument('--out',type=Path,default=ROOT/'outputs');p.add_argument('--threshold',type=float,default=5);p.add_argument('--fee',type=float,default=2);p.add_argument('--mwh',type=float,default=1)
    a=p.parse_args()
    if a.command=='analyze': print(json.dumps(analyze(a.input or ROOT/'data/daylight_data.txt',a.out),indent=2))
    elif a.command=='scenario': print(f'{len(scenario(a.out))} hypothetical scenarios written.')
    else:
        if a.input is None: p.error('evaluate requires --input with externally generated forecasts and settlement data')
        print(json.dumps(evaluate(a.input,a.out,a.threshold,a.fee,a.mwh),indent=2))
