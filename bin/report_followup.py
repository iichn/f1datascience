"""Reproduce paired tyre contrasts and link a detector flag to raw telemetry."""
import argparse
import json
from pathlib import Path
import runpy
from shutil import copyfile

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('analytics', type=Path)
    a = parser.parse_args().analytics
    baseline = a/'verification/full_baseline'
    forecast = a/'verification/validated/task5_relative'
    output = ROOT/'reports/defense'
    laps = pd.read_csv(baseline/'task1/laps_all.csv')
    # Event names are taken from the manifest, preserving accents.
    manifest = json.loads((a/'dataset/manifest.json').read_text(encoding='utf-8'))['sessions']
    metadata = []
    for name, entry in manifest.items():
        if entry['session'] != 'R':
            continue
        frame = pd.read_csv(a/'dataset/session_metadata'/name/'laps.csv',
                            usecols=['Driver','LapNumber','IsAccurate','Deleted','PitInTime','PitOutTime'])
        metadata.append(frame.assign(Year=entry['year'],GrandPrix=entry['event']))
    joined = laps.merge(pd.concat(metadata), on=['Year','GrandPrix','Driver','LapNumber'],validate='one_to_one')
    eligible = joined[joined.IsAccurate.eq(True)&joined.Deleted.ne(True)&joined.PitInTime.isna()&joined.PitOutTime.isna()]
    methods = runpy.run_path(str(ROOT/'data_processor/task1_iichn/tyre_wear.py'))
    clean = methods['clean_laps'](eligible)
    assert len(clean)==34911
    contrasts = {}
    for k in [0,.03,.055,.08]:
        stints = methods['degradation'](clean,fuel_k=k)
        paired = stints.groupby(['Year','GrandPrix','Compound']).DegSecPerLap.median().unstack().dropna(subset=['SOFT','HARD'])
        delta = paired.SOFT-paired.HARD
        rng = np.random.default_rng(42)
        boot = rng.choice(delta.to_numpy(),size=(10000,len(delta)),replace=True).mean(axis=1)
        contrasts[str(k)] = dict(races=len(delta),mean=float(delta.mean()),ci=np.quantile(boot,[.025,.975]).tolist())
    flags = pd.read_csv(baseline/'task3/task3_full_season_anomalies.csv')
    hits = flags[(flags.Speed_Diff < -50)&flags.Brake.eq(False)&flags.GrandPrix.eq('Abu Dhabi Grand Prix')&flags.Session.eq('R')&flags.Year.eq(2021)]
    if hits.empty:
        hits = flags[(flags.Speed_Diff < -50)&flags.Brake.eq(False)]
    hit = hits.iloc[0]
    stem = next(n for n,e in manifest.items() if e['year']==hit.Year and e['event']==hit.GrandPrix and e['session']==hit.Session)
    raw = pd.read_csv(a/'dataset/raw_telemetry'/(stem+'_telemetry.csv'),
                      usecols=['Driver','LapNumber','SessionTime','Speed','Distance','Brake'])
    lap = raw[raw.Driver.eq(hit.Driver)&raw.LapNumber.eq(hit.LapNumber)].sort_values('SessionTime').reset_index(drop=True)
    lap['seconds'] = pd.to_timedelta(lap.SessionTime).dt.total_seconds()
    matched = np.flatnonzero(np.isclose(lap.Distance,hit.Distance,atol=1e-8,rtol=0)&lap.Speed.eq(hit.Speed)&lap.Speed.shift().eq(hit.Prev_Speed))
    assert len(matched)==1, (hit,matched)
    i = matched[0]
    dt = lap.seconds.diff().iat[i]
    assert dt>0
    window = lap.iloc[max(0,i-5):i+6]
    fig,ax = plt.subplots(figsize=(8,3.3))
    ax.plot(window.seconds-lap.seconds.iat[i],window.Speed,'o-')
    ax.axvline(0,color='tab:red',ls='--',label='Пороговое событие')
    ax.set(xlabel='Время относительно события, с',ylabel='Скорость, км/ч')
    ax.legend();fig.tight_layout();fig.savefig(output/'anomaly_window.png',dpi=180);plt.close(fig)
    m = json.loads((forecast/'metrics.json').read_text())
    old = pd.read_csv(a/'verification/validated/task5/predictions_2022.csv').dropna(subset=['CurrentPositionBaseline','GridBaseline'])
    m['previous_ridge_rmse'] = float(np.sqrt(np.mean((old.RidgePrediction-old.FinalPosition)**2)))
    excluded = pd.read_csv(forecast/'excluded.csv')
    m['belgium_2021_exclusions'] = int(excluded.event.str.match('2021_.*Belgian').sum())
    m['other_exclusions'] = len(excluded)-m['belgium_2021_exclusions']
    summary = dict(forecast=m,paired_tyres=contrasts,anomaly=dict(year=int(hit.Year),event=hit.GrandPrix,
                   session=hit.Session,driver=hit.Driver,lap=int(hit.LapNumber),dt=float(dt),
                   delta_kmh=float(hit.Speed_Diff),acceleration_g=float(hit.Speed_Diff/3.6/dt/9.80665)))
    (output/'followup.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    copyfile(forecast/'predictions_2022.csv', output/'predictions_2022_relative.csv')
    print(json.dumps({k:v for k,v in summary.items() if k!='forecast'},ensure_ascii=False))


if __name__=='__main__':
    main()
