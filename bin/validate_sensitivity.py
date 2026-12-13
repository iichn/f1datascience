"""Cluster-aware exploratory intervals and sensitivity checks, using saved intermediates."""
import argparse
import importlib.util
import json
from pathlib import Path
import numpy as np
import pandas as pd

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--dataset',type=Path,required=True)
p.add_argument('--baseline',type=Path,required=True)
p.add_argument('--validated',type=Path,required=True)
p.add_argument('--output',type=Path,required=True)
a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
manifest=json.loads((a.dataset/'manifest.json').read_text(encoding='utf-8'))
metadata=[]
for stem,entry in manifest['sessions'].items():
    frame=pd.read_csv(a.dataset/'session_metadata'/stem/'laps.csv')
    frame=frame[['Driver','LapNumber','IsAccurate','Deleted','PitInTime','PitOutTime']]
    frame['Year']=entry['year'];frame['GrandPrix']=entry['event'];frame['Session']=entry['session'];metadata.append(frame)
meta=pd.concat(metadata,ignore_index=True)
keys=['Year','GrandPrix','Driver','LapNumber']
assert not meta.duplicated(keys+['Session']).any()
source=Path(__file__).absolute().parents[1]/'data_processor/task1_iichn/tyre_wear.py'
spec=importlib.util.spec_from_file_location('tyre_methods',source);methods=importlib.util.module_from_spec(spec);spec.loader.exec_module(methods)
laps=pd.read_csv(a.baseline/'task1/laps_all.csv')
joined=laps.merge(meta[meta.Session=='R'],on=keys,validate='one_to_one')
eligible=joined[(joined.IsAccurate==True)&(joined.Deleted!=True)&joined.PitInTime.isna()&joined.PitOutTime.isna()]
clean=methods.clean_laps(eligible);fuel=[]
for k in [0.,.03,.055,.08]:
    deg=methods.degradation(clean,fuel_k=k)
    for comp,g in deg.groupby('Compound'):
        rng=np.random.default_rng(42)
        groups=[x.DegSecPerLap.to_numpy() for _,x in g.groupby(['Year','GrandPrix'])]
        medians=[float(np.median(np.concatenate([groups[i] for i in rng.integers(0,len(groups),len(groups))]))) for _ in range(1000)]
        lo,hi=np.quantile(medians,[.025,.975])
        fuel.append(dict(fuel_correction=k,compound=comp,stints=len(g),races=len(groups),median_seconds_per_lap=g.DegSecPerLap.median(),ci_low=lo,ci_high=hi))
pd.DataFrame(fuel).to_csv(a.output/'task1_fuel_sensitivity.csv',index=False)
anomalies=pd.read_csv(a.baseline/'task3/task3_full_season_anomalies.csv')
anomalies=anomalies.merge(meta,on=keys+['Session'],validate='many_to_one')
filtered=anomalies[(anomalies.Speed>30)&(anomalies.Distance>150)&(anomalies.IsAccurate==True)&
    (anomalies.Deleted!=True)&anomalies.PitInTime.isna()&anomalies.PitOutTime.isna()].copy()
filtered['ReviewFlag']=np.where((filtered.Speed_Diff < -50)&(filtered.Brake==False),'speed_drop_without_brake','other_threshold_event')
filtered.to_csv(a.output/'task3_review_candidates.csv',index=False)
corners=pd.read_csv(a.validated/'task2/corners.csv')
event_means=corners.groupby(['Team','Driver1','Driver2','Year','GrandPrix'])[['dMinSpeed','dBrakeBeforeApex','dThrottleAfterApex']].mean().reset_index()
intervals=[]
for (team,d1,d2),g in event_means.groupby(['Team','Driver1','Driver2']):
    for metric in ['dMinSpeed','dBrakeBeforeApex','dThrottleAfterApex']:
        values=g[metric].dropna().to_numpy()
        if len(values)<3:continue
        rng=np.random.default_rng(42);means=values[rng.integers(0,len(values),size=(2000,len(values)))].mean(axis=1)
        lo,hi=np.quantile(means,[.025,.975]);intervals.append(dict(Team=team,Driver1=d1,Driver2=d2,metric=metric,
            events=len(values),equal_event_mean=float(values.mean()),ci_low=lo,ci_high=hi))
pd.DataFrame(intervals).to_csv(a.output/'task2_event_bootstrap.csv',index=False)
report=dict(task1=dict(baseline_clean_laps=len(pd.read_csv(a.baseline/'task1/laps_clean.csv')),validated_clean_laps=len(clean),fuel_sensitivity=fuel),
    task2=dict(driver_events=len(pd.read_csv(a.validated/'task2/driver_style.csv')),corners=len(corners),
        uncertainty='Equal event weight; event bootstrap percentile intervals; exploratory, not multiple-comparison adjusted; not causal.'),
    task3=dict(original_events=len(anomalies),review_candidates=len(filtered),flags=filtered.ReviewFlag.value_counts().to_dict(),
        rules='Speed>30, Distance>150, accurate/not deleted lap, no pit in/out; original green-track threshold events',
        limitations='No labelled failures, no precision/recall; original differences are not normalized by elapsed time.'),
    limitations=['Fuel coefficients are sensitivity scenarios, not calibrated physical measurements.',
                 'Tyre bootstrap resamples races; intervals do not remove fuel/traffic/temperature confounding.',
                 'Task 2 tyre compound and qualifying segment are still not matched.'])
(a.output/'metrics.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2))
