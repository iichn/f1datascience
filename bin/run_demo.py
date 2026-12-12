"""One-command container integration demo using bundled real CSV samples."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
ROOT=Path(__file__).absolute().parents[1]
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--output',type=Path,default=ROOT/'verification/demo')
p.add_argument('--namespace',default='bundled-v1')
p.add_argument('--keep-services',action='store_true')
a=p.parse_args()
if not re.fullmatch('[a-z0-9-]+',a.namespace):p.error('namespace must use lowercase letters, digits, hyphens')
a.output=a.output.absolute();a.output.mkdir(parents=True,exist_ok=True)
(a.output/'summary.json').write_text(json.dumps({'status':'running'}),encoding='utf-8')
env=os.environ.copy();env['F1_MONGO_URI']='mongodb://127.0.0.1:27018/'
env['F1_MONGO_DB']='f1_demo_'+a.namespace.replace('-','_');env['F1_MONGO_COLLECTION']='telemetry'
compose=['docker','compose','-f',str(ROOT/'compose.demo.yaml')]
csv=[ROOT/'samples'/f'sample_{year}_Round_01_Bahrain_Grand_Prix_{session}_telemetry.csv' for year in [2021,2022] for session in ['R','Q']]
for f in csv:
    if not f.exists():raise FileNotFoundError(f)
def execute(args,log):
    with (a.output/log).open('w',encoding='utf-8') as stream:
        subprocess.run(args,env=env,stdout=stream,stderr=subprocess.STDOUT,check=True)
try:
    print('Starting Kafka and MongoDB...',flush=True);execute(compose+['up','-d','--wait'],'compose.log')
    ingest=[sys.executable,'-X','utf8',str(ROOT/'bin/demo_ingest.py'),'--csv',*[str(f) for f in csv],
            '--output',str(a.output),'--topic','f1-demo-'+a.namespace,'--database',env['F1_MONGO_DB']]
    print('First ingestion...',flush=True);execute(ingest,'first.log')
    first=json.loads((a.output/'ingestion.json').read_text())
    (a.output/'first_ingestion.json').write_text(json.dumps(first,indent=2),encoding='utf-8')
    print('Replay / duplicate check...',flush=True);execute(ingest,'replay.log')
    second=json.loads((a.output/'ingestion.json').read_text())
    assert first['mongo_after']==second['mongo_after']==second['expected_unique_rows']
    assert second['mongo_before']==second['mongo_after']
    print('Spark MongoDB connector check...',flush=True)
    execute([sys.executable,'-X','utf8',str(ROOT/'bin/demo_spark_check.py'),'--output',str(a.output)],'spark.log')
    spark=json.loads((a.output/'spark_check.json').read_text())
    assert spark['status']=='passed'
    summary=dict(status='passed',first_ingestion=first,replay=second,spark=spark,
                 scope='Bundled samples only; standalone local Kafka/MongoDB, not full analytical results or failover test')
    (a.output/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary,indent=2),flush=True)
except Exception as exc:
    (a.output/'summary.json').write_text(json.dumps({'status':'failed','error':str(exc)},indent=2),encoding='utf-8')
    raise
finally:
    if not a.keep_services:
        print('Stopping demo containers (volumes retained)...',flush=True)
        execute(compose+['stop'],'stop.log')
