"""Chronological optical holdout and market walk-forward research.
Market inputs must be normalized from official timestamped reports; see docs/market_data.md.
"""
import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd
from helios import ROOT, load_log, evaluate

def ridge_predict(x,y,z,alpha=10):
    x,y,z=np.asarray(x,float),np.asarray(y,float),np.asarray(z,float)
    mu=x.mean(axis=0); sd=x.std(axis=0); sd[sd==0]=1
    a=(x-mu)/sd
    coef=np.linalg.solve(a.T@a+alpha*np.eye(a.shape[1]),a.T@(y-y.mean()))
    return y.mean()+((z-mu)/sd)@coef

def optical(out):
    d,_=load_log(ROOT/'data/daylight_data.txt')
    d=d.loc[~d.covered].reset_index(drop=True)
    x=pd.DataFrame({'b':d.blue_v,'r':d.red_v,'b_lag':d.blue_v.shift(30),
        'r_lag':d.red_v.shift(30),'b_avg':d.blue_v.rolling(30).mean(),
        'r_avg':d.red_v.rolling(30).mean()})
    split=len(d)//2
    records=[]
    for h in (30,90):
        y=d.blue_v.shift(-h)
        valid=x.notna().all(axis=1)&y.notna()
        train=(x.index+h<split)&valid; test=(x.index>=split)&valid
        pred=ridge_predict(x.loc[train],y[train],x.loc[test])
        records.append(dict(horizon_minutes=h/6,training_pairs=int(train.sum()),
            test_pairs=int(test.sum()),ridge_mae_v=float(np.mean(abs(pred-y[test]))),
            persistence_mae_v=float(np.mean(abs(d.blue_v[test]-y[test])))))
    out.mkdir(parents=True,exist_ok=True)
    pd.DataFrame(records).to_csv(out/'optical_holdout.csv',index=False)
    return records

def times(d,cols):
    for c in cols:
        if not d[c].astype(str).str.contains(r'(Z|[+-]\d{2}:\d{2})$',regex=True).all():
            raise ValueError(f'{c}: explicit timezone required')
        d[c]=pd.to_datetime(d[c],utc=True,errors='raise')
    return d

def finite(d,cols):
    if not np.isfinite(d[cols].to_numpy(float)).all(): raise ValueError('Missing/nonfinite numeric inputs')

def market(prices,forecasts,out,min_days=14,threshold=5,fee=2):
    """One zone, daily expanding training, no target-hour actuals as predictors."""
    p=times(pd.read_csv(prices),['delivery_start','label_available_at'])
    f=times(pd.read_csv(forecasts),['delivery_start','published_at'])
    pc=['da_cad_mwh','rt_cad_mwh','actual_solar_mw']
    fc=['solar_forecast_mw','wind_forecast_mw','demand_forecast_mw']
    finite(p,pc); finite(f,fc)
    if p.empty or p.delivery_start.duplicated().any(): raise ValueError('Prices must contain one row per delivery hour in a single virtual zone')
    if f.duplicated(['delivery_start','published_at']).any(): raise ValueError('Duplicate forecast vintages')
    if not (p.label_available_at>=p.delivery_start+pd.Timedelta(hours=1)).all():
        raise ValueError('Label availability must be after delivery')
    # IESO dispatch hours are fixed EST; the submission deadline uses prevailing time.
    fixed=p.delivery_start.dt.tz_convert('Etc/GMT+5')
    dispatch_dates=fixed.dt.date
    gate_naive=pd.to_datetime(dispatch_dates)-pd.Timedelta(days=1)+pd.Timedelta(hours=10)
    p['gate_close']=gate_naive.dt.tz_localize('America/Toronto').dt.tz_convert('UTC')
    p['issued_at']=p.gate_close-pd.Timedelta(minutes=5)
    p['dispatch_date']=dispatch_dates
    p['hour']=fixed.dt.hour
    p['spread']=p.rt_cad_mwh-p.da_cad_mwh
    j=f.merge(p[['delivery_start','issued_at']],on='delivery_start',validate='many_to_one')
    j=j[j.published_at<=j.issued_at].sort_values('published_at').drop_duplicates('delivery_start',keep='last')
    d=p.merge(j[['delivery_start','published_at']+fc],on='delivery_start',validate='one_to_one').sort_values('delivery_start')
    d['sin_h']=np.sin(2*np.pi*d.hour/24);d['cos_h']=np.cos(2*np.pi*d.hour/24)
    d['net_load_forecast']=d.demand_forecast_mw-d.solar_forecast_mw-d.wind_forecast_mw
    features=fc+['net_load_forecast','sin_h','cos_h']
    baseline_features=['wind_forecast_mw','demand_forecast_mw','sin_h','cos_h']
    result=[]
    for date,test in d.groupby('dispatch_date',sort=True):
        issue=test.issued_at.iloc[0]
        train=d[(d.label_available_at<issue)&(d.dispatch_date<date)]
        if train.dispatch_date.nunique()<min_days: continue
        z=test.copy()
        z['forecast_spread']=ridge_predict(train[features],train.spread,test[features])
        z['baseline_spread']=ridge_predict(train[baseline_features],train.spread,test[baseline_features])
        z['training_days']=train.dispatch_date.nunique()
        result.append(z)
    if not result: raise ValueError('Insufficient available historical training days or pre-gate forecast vintages')
    out.mkdir(parents=True,exist_ok=True)
    predictions=pd.concat(result).sort_values('delivery_start')
    path=out/'walk_forward_forecasts.csv';predictions.to_csv(path,index=False)
    metrics=evaluate(path,out,threshold,fee)
    metrics['coverage']={'price_hours':len(p),'joined_hours':len(d),'scored_hours':len(predictions),'min_training_days':min_days}
    metrics['solar_forecast_mae_mw']=float((predictions.solar_forecast_mw-predictions.actual_solar_mw).abs().mean())
    (out/'walk_forward_metrics.json').write_text(json.dumps(metrics,indent=2)+'\n')
    return metrics

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['optical','market'])
    parser.add_argument('--prices',type=Path);parser.add_argument('--forecasts',type=Path)
    parser.add_argument('--out',type=Path,default=ROOT/'outputs'/'backtest')
    parser.add_argument('--min-days',type=int,default=14);parser.add_argument('--threshold',type=float,default=5);parser.add_argument('--fee',type=float,default=2)
    a=parser.parse_args()
    if a.command=='optical': print(json.dumps(optical(a.out),indent=2))
    else:
        if not a.prices or not a.forecasts: parser.error('market requires --prices and --forecasts')
        print(json.dumps(market(a.prices,a.forecasts,a.out,a.min_days,a.threshold,a.fee),indent=2))
