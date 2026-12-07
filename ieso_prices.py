"""Download official IESO price reports via the open-source gridstatus client.
Research only: latest published archive values are not necessarily vintage-correct.
"""
import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd
from helios import evaluate

ZONE = 'TORONTO'
TZ = 'Etc/GMT+5'

def normalize(frame, minutes, zone=ZONE):
    cols = ['Interval Start', 'Interval End', 'Location', 'LMP']
    if not set(cols).issubset(frame.columns):
        raise ValueError(f'Unexpected gridstatus schema: {list(frame.columns)}')
    d = frame.loc[frame.Location.str.upper().str.replace(':HUB','',regex=False)==zone.upper(),cols].copy()
    if d.empty: raise ValueError(f'No observations for {zone}')
    for col in cols[:2]:
        if not d[col].map(lambda x: pd.Timestamp(x).tzinfo is not None).all():
            raise ValueError('Naive timestamp')
        d[col] = pd.to_datetime(d[col],utc=True)
    d['LMP'] = pd.to_numeric(d.LMP,errors='raise')
    if not np.isfinite(d.LMP).all(): raise ValueError('Nonfinite price')
    if not (d['Interval End']-d['Interval Start']==pd.Timedelta(minutes=minutes)).all():
        raise ValueError('Incorrect interval duration')
    if not (d['Interval Start']==d['Interval Start'].dt.floor(f'{minutes}min')).all():
        raise ValueError('Misaligned timestamps')
    if d['Interval Start'].duplicated().any():
        raise ValueError('Duplicate timestamps; inspect revisions before proceeding')
    return d.sort_values('Interval Start')

def join_prices(da,rt,zone=ZONE):
    da=normalize(da,60,zone); rt=normalize(rt,5,zone)
    rt['delivery_start']=rt['Interval Start'].dt.floor('h')
    grouped=rt.groupby('delivery_start').LMP.agg(['size','mean'])
    complete=grouped[grouped['size']==12].rename(columns={'mean':'rt_cad_mwh'})
    d=da.rename(columns={'Interval Start':'delivery_start','LMP':'da_cad_mwh'})
    result=d[['delivery_start','da_cad_mwh']].merge(complete[['rt_cad_mwh']],left_on='delivery_start',right_index=True,validate='one_to_one')
    audit={'zone':zone,'da_hours':len(da),'rt_intervals':len(rt),'rt_complete_hours':len(complete),
           'rt_incomplete_hours':int((grouped['size']!=12).sum()),'matched_hours':len(result),
           'unmatched_da_hours':len(da)-len(result)}
    return result.sort_values('delivery_start'),audit

def download(start,end,out,zone=ZONE):
    from gridstatus import IESO
    out.mkdir(parents=True,exist_ok=True)
    a,b=pd.Timestamp(start),pd.Timestamp(end)
    if a.tzinfo is not None or b.tzinfo is not None or a!=a.normalize() or b!=b.normalize() or b<=a:
        raise ValueError('Use fixed-EST calendar dates YYYY-MM-DD, end exclusive')
    api=IESO(); da=[];rt=[]; failures=[]
    for day in pd.date_range(a,b,inclusive='left'):
        try:
            ds=day.strftime('%Y-%m-%d'); de=(day+pd.Timedelta(days=1)).strftime('%Y-%m-%d')
            x=api.get_lmp_day_ahead_hourly_virtual_zonal(ds)
            y=api.get_lmp_real_time_5_min_virtual_zonal(ds,end=de)
            # Filter to requested day, regardless of API boundary convention.
            lo=day.tz_localize(TZ).tz_convert('UTC'); hi=lo+pd.Timedelta(days=1)
            for frame, dest in [(x,da),(y,rt)]:
                t=pd.to_datetime(frame['Interval Start'],utc=True)
                dest.append(frame.loc[(t>=lo)&(t<hi)].copy())
            print(f'{ds}: downloaded',flush=True)
        except Exception as e:
            failures.append({'day':str(day.date()),'error':repr(e)})
            print(f'{day.date()}: {e}',flush=True)
    (out/'download_failures.json').write_text(json.dumps(failures,indent=2))
    if not da or not rt: raise RuntimeError('No market data retrieved; see download_failures.json')
    da=pd.concat(da,ignore_index=True);rt=pd.concat(rt,ignore_index=True)
    da.to_csv(out/'raw_da.csv',index=False);rt.to_csv(out/'raw_rt.csv',index=False)
    prices,audit=join_prices(da,rt,zone)
    prices.to_csv(out/'prices_only.csv',index=False)
    audit.update({'requested_start':start,'requested_end_exclusive':end,'failed_days':len(failures),
                  'retrieved_at_utc':pd.Timestamp.now(tz='UTC').isoformat(),
                  'vintage_verified':False,'expected_hours':int((b-a).days*24)})
    (out/'coverage.json').write_text(json.dumps(audit,indent=2))
    return prices

def price_only(prices,out,min_days=14,fee=2,threshold=5,lag_days=3):
    """Historical seasonal median vs no-trade. Conservative assumed label lag, not verified vintage."""
    if min_days<1 or lag_days<1: raise ValueError('Positive training and label delay required')
    d=prices.copy()
    if not d.delivery_start.map(lambda x: pd.Timestamp(x).tzinfo is not None).all():
        raise ValueError('Timezone-qualified delivery_start required')
    d.delivery_start=pd.to_datetime(d.delivery_start,utc=True)
    if d.delivery_start.duplicated().any() or not np.isfinite(d[['da_cad_mwh','rt_cad_mwh']]).all().all():
        raise ValueError('Invalid price rows')
    d=d.sort_values('delivery_start')
    fixed=d.delivery_start.dt.tz_convert(TZ)
    d['day']=fixed.dt.date;d['hour']=fixed.dt.hour;d['weekday']=fixed.dt.dayofweek
    d['spread']=d.rt_cad_mwh-d.da_cad_mwh
    d['gate_close']=(pd.to_datetime(d.day)-pd.Timedelta(days=1)+pd.Timedelta(hours=10)).dt.tz_localize('America/Toronto').dt.tz_convert('UTC')
    d['issued_at']=d.gate_close-pd.Timedelta(minutes=5)
    # No publication vintages here: exclude recently delivered prices with a fixed delay.
    d['assumed_available_at']=d.delivery_start+pd.Timedelta(hours=1,days=lag_days)
    records=[]
    for day,test in d.groupby('day'):
        train=d[(d.assumed_available_at<test.issued_at.iloc[0])&(d.day<day)]
        if train.day.nunique()<min_days: continue
        for row in test.itertuples():
            same=train[(train.hour==row.hour)&(train.weekday==row.weekday)]
            if len(same)<3: same=train[train.hour==row.hour]
            if len(same)<3: continue
            records.append(dict(delivery_start=row.delivery_start,gate_close=row.gate_close,
                issued_at=row.issued_at,da_cad_mwh=row.da_cad_mwh,rt_cad_mwh=row.rt_cad_mwh,
                forecast_spread=float(same.spread.median()),baseline_spread=0.0,training_hours=len(same)))
    if not records: raise ValueError('Not enough historical training rows')
    out.mkdir(parents=True,exist_ok=True);p=out/'price_only_predictions.csv'
    pd.DataFrame(records).to_csv(p,index=False)
    metrics=evaluate(p,out,threshold,fee)
    metrics['limitations']={'vintage_verified':False,'assumed_label_lag_days':lag_days,
        'no_solar_features':True,'all_bids_assumed_cleared':True,'assumed_fee_cad_mwh':fee}
    (out/'price_only_metrics.json').write_text(json.dumps(metrics,indent=2))
    return metrics

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--start');p.add_argument('--end');p.add_argument('--prices',type=Path)
    p.add_argument('--zone',default=ZONE);p.add_argument('--out',type=Path,default=Path('outputs/ieso'))
    p.add_argument('--min-days',type=int,default=14);p.add_argument('--lag-days',type=int,default=3)
    p.add_argument('--threshold',type=float,default=5);p.add_argument('--fee',type=float,default=2)
    a=p.parse_args()
    if a.prices: d=pd.read_csv(a.prices)
    elif a.start and a.end: d=download(a.start,a.end,a.out,a.zone)
    else: p.error('provide --prices or --start and --end')
    print(json.dumps(price_only(d,a.out,a.min_days,a.fee,a.threshold,a.lag_days),indent=2))
