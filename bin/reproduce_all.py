"""Sequential baseline runs; no concurrent Spark jobs, separate logs and timings."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--input',type=Path,required=True)
p.add_argument('--output',type=Path,required=True)
a=p.parse_args()
a.output.mkdir(parents=True,exist_ok=True)
results=[]
for task in range(1,6):
    out=a.output/f'task{task}';out.mkdir(exist_ok=True)
    print(f'START TASK {task}',flush=True)
    start=time.perf_counter()
    with (out/'console.log').open('w',encoding='utf-8') as log:
        proc=subprocess.run([sys.executable,'-X','utf8',str(Path(__file__).absolute().parent/'reproduce.py'),
            '--task',str(task),'--input-format','parquet','--input',str(a.input.absolute()),'--output',str(out.absolute())],stdout=log,stderr=subprocess.STDOUT)
    entry=dict(task=task,exit_code=proc.returncode,seconds=time.perf_counter()-start)
    results.append(entry)
    (a.output/'runs.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
    print('FINISHED',entry,flush=True)
    if proc.returncode:raise SystemExit(proc.returncode)
