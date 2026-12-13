"""Acceptance checks against independent lap metadata and temporal provenance."""
import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--dataset',type=Path,required=True)
p.add_argument('--validated',type=Path,required=True)
a=p.parse_args();manifest=json.loads((a.dataset/'manifest.json').read_text(encoding='utf-8'))
expected=[]
for stem,entry in manifest['sessions'].items():
    if entry['session']!='Q':continue
    df=pd.read_csv(a.dataset/'session_metadata'/stem/'laps.csv')
    df=df[(df.IsAccurate==True)&(df.Deleted!=True)&df.LapTime.notna()].copy()
    df['ExpectedLapTime']=pd.to_timedelta(df.LapTime).dt.total_seconds()
    df=df.sort_values(['ExpectedLapTime','LapNumber']).drop_duplicates('Driver')
    df=df[df.ExpectedLapTime<=df.ExpectedLapTime.min()*1.07]
    df['Year']=entry['year'];df['GrandPrix']=entry['event'];expected.append(df[['Year','GrandPrix','Driver','ExpectedLapTime']])
expected=pd.concat(expected,ignore_index=True)
actual=pd.read_csv(a.validated/'task2/driver_style.csv')
assert len(actual)==len(expected)
joined=expected.merge(actual,on=['Year','GrandPrix','Driver'],validate='one_to_one')
assert len(joined)==len(expected)
assert np.allclose(joined.ExpectedLapTime,joined.LapTime,rtol=0,atol=1e-8)
features=pd.read_csv(a.validated/'task5/features.csv')
assert features[features.Year==2021].Event.nunique()==21
assert set(features[features.Year==2021].Event).isdisjoint(features[features.Year==2022].Event)
assert (features.LatestLapFeatureTimeSec<=features.ForecastTimeSec).all()
assert (features.LatestWeatherFeatureTimeSec.dropna()<=features.loc[features.LatestWeatherFeatureTimeSec.notna(),'ForecastTimeSec']).all()
pred=pd.read_csv(a.validated/'task5/predictions_2022.csv')
assert (pred.Year==2022).all()
assert not pred.duplicated(['Event','Driver']).any()
m=json.loads((a.validated/'task5/metrics.json').read_text())
assert m['status']=='complete'
common=pred.dropna(subset=['RidgePrediction','GridBaseline','CurrentPositionBaseline','FinalPosition'])
assert len(common)==m['common_evaluation_rows']
for c in ['RidgePrediction','GridBaseline','CurrentPositionBaseline']:
    assert np.isclose((common[c]-common.FinalPosition).abs().mean(),m['metrics'][c]['mae'])
cl=json.loads((a.validated/'task4/metrics.json').read_text())
assert cl['selected_k']==max(cl['candidates'],key=lambda x:x['silhouette'])['k']
tracks=pd.read_csv(a.validated/'task4/track_clusters.csv')
assert not (tracks.GrandPrix=='Styrian Grand Prix').any()
report=dict(status='passed',best_accurate_quali_driver_events=len(joined),
    exact_lap_time_match_to_independent_metadata=True,no_future_lap_or_weather_features=True,
    chronological_train_test_disjoint=True,common_sample_metrics_recomputed=True,cluster_selection_matches_criterion=True)
(a.validated/'acceptance_checks.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2))
