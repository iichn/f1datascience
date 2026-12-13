"""Collect small, reviewable baseline results; do not publish raw telemetry or large intermediates."""
import argparse
import json
import platform
import importlib.metadata
import sys
from pathlib import Path
import shutil
import pandas as pd

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--runs',type=Path,required=True)
p.add_argument('--output',type=Path,required=True)
a=p.parse_args()
runs=json.loads((a.runs/'runs.json').read_text(encoding='utf-8'))
if len(runs)!=5 or any(r['exit_code'] for r in runs):raise SystemExit('Five successful runs required')
a.output.mkdir(parents=True,exist_ok=True)
summary={'status':'baseline only; not final scientific conclusions','timings':runs,'tasks':{},
         'limitations':['Parquet replay is not an end-to-end Kafka/MongoDB test.',
                        'No horizontal scaling was measured.',
                        'Original task 2 full-data selection does not filter inaccurate/deleted laps.',
                        'Anomaly labels are heuristic flags, not verified technical failures.',
                        'Task 4 uses fixed k=4 and GrandPrix names, not independently verified circuit identities.',
                        'Task 5 includes whole-session weather and random driver-event split: metrics are not honest early-race forecasting performance.']}
for task in range(1,6):
    d=a.runs/f'task{task}';r=json.loads((d/'run.json').read_text(encoding='utf-8'))
    if r['status']!='complete':raise SystemExit(f'Incomplete task {task}')
    if (d/'metrics.json').exists():r['metrics']=json.loads((d/'metrics.json').read_text(encoding='utf-8'))
    if task==2:
        r.update(driver_events=len(pd.read_csv(d/'driver_style.csv')),pairs=len(pd.read_csv(d/'pairs_summary.csv')),corners=len(pd.read_csv(d/'corners.csv')))
        shutil.copy2(d/'pairs_summary.csv',a.output/'task2_pairs_summary.csv')
    if task==3:
        frame=pd.read_csv(d/'task3_full_season_anomalies.csv');r.update(flagged_events=len(frame),original_label_counts=frame.groupby('Anomaly_Reason').size().to_dict())
    if task==4:shutil.copy2(d/'track_clusters.csv',a.output/'task4_track_clusters.csv')
    summary['tasks'][str(task)]=r
    for f in d.glob('*.png'):shutil.copy2(f,a.output/f'task{task}_{f.name}')
summary['environment']={'platform':platform.platform(),'python':sys.version.split()[0],
    'packages':{name:importlib.metadata.version(name) for name in ['pyspark','pandas','pyarrow','fastf1','numpy','scipy']},
    'timing_scope':'Local Parquet replay including Spark startup; excludes acquisition, CSV conversion, Kafka and MongoDB.'}
input_dir=Path(summary['tasks']['1']['input'])
for name in ['_replay_manifest.json','replay_manifest.json']:
    if (input_dir/name).exists():
        replay=json.loads((input_dir/name).read_text(encoding='utf-8'))
        summary['dataset']={'sessions':len(replay['sessions']),'telemetry_rows':replay['rows'],
            'original_rows':sum(x['original_rows'] for x in replay['sessions']),
            'recovered_rows':sum(x['rows']-x['original_rows'] for x in replay['sessions'])}
        break
(a.output/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(summary,ensure_ascii=False,indent=2))
