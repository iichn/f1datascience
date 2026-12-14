"""Leakage-free position forecast at each driver's own completed lap 15.

Local pandas/sklearn evaluation, not a Spark MLlib benchmark. Main test: train 2021,
test 2022. All hyperparameters fixed in advance; group CV is an additional diagnostic.
"""
import argparse
import json
from pathlib import Path
import time
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

NUM=['GridPosition','AvgLapTime','BestLapTime','LapTimeStd','TyreAge','EarlyAirTemp','EarlyTrackTemp','EarlyRain']
CAT=['Team','Compound']


def model(num=NUM, cat=CAT):
    numeric=make_pipeline(SimpleImputer(strategy='median',keep_empty_features=True),StandardScaler())
    categorical=make_pipeline(SimpleImputer(strategy='most_frequent'),OneHotEncoder(handle_unknown='ignore'))
    return make_pipeline(ColumnTransformer([('num',numeric,num),('cat',categorical,cat)]),Ridge(alpha=10,solver='lsqr'))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dataset',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--relative',action='store_true',help='Use cutoff-safe relative pace instead of raw times and team identity')
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    (a.output/'metrics.json').write_text(json.dumps({'status':'running'}),encoding='utf-8')
    started=time.perf_counter(); manifest=json.loads((a.dataset/'manifest.json').read_text(encoding='utf-8'))
    rows=[];excluded=[]
    for stem,entry in manifest['sessions'].items():
        if entry['session']!='R':continue
        meta=a.dataset/'session_metadata'/stem
        laps=pd.read_csv(meta/'laps.csv');results=pd.read_csv(meta/'results.csv');weather=pd.read_csv(meta/'weather_data.csv')
        laps['EndSec']=pd.to_timedelta(laps.Time).dt.total_seconds()
        laps['StartSec']=pd.to_timedelta(laps.LapStartTime).dt.total_seconds()
        laps['LapSec']=pd.to_timedelta(laps.LapTime).dt.total_seconds()
        weather['TimeSec']=pd.to_timedelta(weather.Time).dt.total_seconds()
        field=laps[(laps.IsAccurate==True)&(laps.Deleted!=True)&laps.PitInTime.isna()&laps.PitOutTime.isna()&laps.LapSec.notna()]
        for driver,own in laps.groupby('Driver'):
            lap15=own[(own.LapNumber==15)&own.EndSec.notna()]
            if lap15.empty:
                excluded.append(dict(event=stem,driver=driver,reason='no recorded completion time for lap 15; target not inspected'))
                continue
            cutoff=float(lap15.EndSec.iloc[0]);start=float(own.StartSec.min())
            prior=own[(own.EndSec<=cutoff)&(own.LapNumber<=15)].sort_values('LapNumber')
            clean=prior[(prior.IsAccurate==True)&(prior.Deleted!=True)&prior.PitInTime.isna()&prior.PitOutTime.isna()&prior.LapSec.notna()]
            result=results[results.Abbreviation==driver]
            if result.empty or clean.empty:
                excluded.append(dict(event=stem,driver=driver,reason='no results or usable past laps'));continue
            result=result.iloc[0]
            if pd.isna(result.Position):
                excluded.append(dict(event=stem,driver=driver,reason='missing evaluation target'));continue
            past_weather=weather[(weather.TimeSec>=start)&(weather.TimeSec<=cutoff)]
            first=prior.iloc[0];last=lap15.iloc[0]
            row=dict(Year=entry['year'],Event=stem,Driver=driver,FinalPosition=float(result.Position),
                GridPosition=(np.nan if pd.isna(result.GridPosition) else float(result.GridPosition) if result.GridPosition>0 else 21.),
                CurrentPosition=float(last.Position),Team=str(first.Team),Compound=str(first.Compound),
                AvgLapTime=clean.LapSec.mean(),BestLapTime=clean.LapSec.min(),LapTimeStd=clean.LapSec.std(),
                TyreAge=float(last.TyreLife),EarlyAirTemp=past_weather.AirTemp.mean(),EarlyTrackTemp=past_weather.TrackTemp.mean(),
                EarlyRain=float(past_weather.Rainfall.any()) if len(past_weather) else np.nan,
                ForecastTimeSec=cutoff,LatestLapFeatureTimeSec=float(clean.EndSec.max()),
                LatestWeatherFeatureTimeSec=float(past_weather.TimeSec.max()) if len(past_weather) else np.nan,
                UsableEarlyLaps=len(clean))
            assert row['LatestLapFeatureTimeSec']<=cutoff
            assert not len(past_weather) or row['LatestWeatherFeatureTimeSec']<=cutoff
            if a.relative:
                observed=field[(field.EndSec<=cutoff)&(field.LapNumber<=15)]
                reference=observed.groupby('LapNumber').LapSec.agg(['median','count'])
                reference=reference.loc[reference['count']>=5,'median']
                own_delta=clean.LapSec-clean.LapNumber.map(reference)
                teammates=observed[(observed.Team==first.Team)&(observed.Driver!=driver)]
                teammate_delta=teammates.LapSec-teammates.LapNumber.map(reference)
                row.update(RelMean=own_delta.mean(),RelBest=own_delta.min(),
                           RelStd=own_delta.std(),TeamRelPace=teammate_delta.median())
            rows.append(row)
    df=pd.DataFrame(rows);df.to_csv(a.output/'features.csv',index=False)
    pd.DataFrame(excluded).to_csv(a.output/'excluded.csv',index=False)
    train=df[df.Year==2021];test=df[df.Year==2022].copy()
    assert set(train.Event).isdisjoint(test.Event)
    num=[x for x in NUM if x not in ['AvgLapTime','BestLapTime','LapTimeStd']]+['RelMean','RelBest','RelStd','TeamRelPace'] if a.relative else NUM
    cat=['Compound'] if a.relative else CAT
    columns=num+cat
    estimator=model(num,cat);estimator.fit(train[columns],train.FinalPosition)
    test['RidgePrediction']=np.clip(estimator.predict(test[columns]),1,20)
    test['GridBaseline']=test.GridPosition.clip(1,20)
    test['CurrentPositionBaseline']=test.CurrentPosition.clip(1,20)
    predictions=['RidgePrediction','GridBaseline','CurrentPositionBaseline']
    usable=test.dropna(subset=predictions+['FinalPosition']).copy()
    metrics={c:dict(mae=mean_absolute_error(usable.FinalPosition,usable[c]),r2=r2_score(usable.FinalPosition,usable[c]),
                    rmse=float(np.sqrt(np.mean((usable.FinalPosition-usable[c])**2)))) for c in predictions}
    # Paired race-cluster bootstrap: common test sample and same sampled races for all methods.
    usable['ModelError']=(usable.RidgePrediction-usable.FinalPosition).abs()
    usable['GridError']=(usable.GridBaseline-usable.FinalPosition).abs()
    groups=[g for _,g in usable.groupby('Event')];rng=np.random.default_rng(42);deltas=[]
    for _ in range(2000):
        sampled=[groups[i] for i in rng.integers(0,len(groups),len(groups))]
        deltas.append(sum((g.ModelError-g.GridError).sum() for g in sampled)/sum(len(g) for g in sampled))
    cv=[];folds=GroupKFold(n_splits=5)
    for i,(tr,te) in enumerate(folds.split(df,groups=df.Event)):
        assert set(df.iloc[tr].Event).isdisjoint(df.iloc[te].Event)
        m=model(num,cat);m.fit(df.iloc[tr][columns],df.iloc[tr].FinalPosition)
        pred=np.clip(m.predict(df.iloc[te][columns]),1,20)
        cv.append(dict(fold=i,train_events=df.iloc[tr].Event.nunique(),test_events=df.iloc[te].Event.nunique(),
                       mae=mean_absolute_error(df.iloc[te].FinalPosition,pred),grid_mae=mean_absolute_error(df.iloc[te].FinalPosition,df.iloc[te].GridPosition.fillna(df.iloc[tr].GridPosition.median()).clip(1,20))))
    test.to_csv(a.output/'predictions_2022.csv',index=False)
    report=dict(status='complete',method='Ridge alpha10, one-hot categories, train-only imputation and scaling; pandas/sklearn',
        primary_test='train 2021, untouched 2022; features available by recorded completion of each driver own lap15',
        train_rows=len(train),test_rows=len(test),common_evaluation_rows=len(usable),train_events=train.Event.nunique(),test_events=test.Event.nunique(),
        excluded_driver_events=len(excluded),metrics=metrics,model_minus_grid_mae_95pct_race_bootstrap=list(np.quantile(deltas,[.025,.975])),
        group_cv_diagnostic=cv,seconds=time.perf_counter()-started,
        limitations=['Forecast origin differs between drivers; not a simultaneous lap15-leader forecast.',
                     'Drivers without recorded lap15 completion excluded using only eligibility at forecast origin.',
                     'Group CV mixes seasons and is NOT an additional chronological test.',
                     'No claim of causal feature importance; no hyperparameter search on 2022.',
                     'Position regression does not enforce a unique ordering of drivers.',
                     'Missing grid positions are imputed using training data only; CV grid baseline also uses training median when missing.',
                     'Primary model uses lap timing, tyres and observed early weather, not the baseline telemetry-weighted features.'])
    report['features']=columns
    report['relative_pace']=a.relative
    if a.relative:
        report['method']='Ridge alpha10; cutoff-safe relative lap pace and teammate pace; no team identity'
        report['primary_test'] = ('train 2021, retrospective evaluation on previously viewed 2022; '
                                  'features available by recorded completion of each driver own lap15')
    (a.output/'metrics.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report,indent=2))


if __name__=='__main__':main()
