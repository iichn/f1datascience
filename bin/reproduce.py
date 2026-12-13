"""Execute one original analytical task, with selectable source and isolated output directory."""
import argparse
import importlib.util
import json
import hashlib
import os
from pathlib import Path
import sys
import time

ROOT=Path(__file__).absolute().parents[1]
sys.path.insert(0,str(ROOT))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--task',choices=['1','2','3','4','5'],required=True)
    p.add_argument('--input-format',choices=['mongodb','parquet'],default='mongodb')
    p.add_argument('--input',type=Path)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--validated',action='store_true',help='Apply documented validation filters for tasks 2 and 4')
    a=p.parse_args()
    if a.validated and a.task not in ('2','4'):
        p.error('--validated supported only for tasks 2 and 4; use validation scripts for other tasks')
    os.environ['F1_VALIDATED']='1' if a.validated else '0'
    if a.input_format=='parquet' and not a.input:p.error('--input required for parquet')
    out=a.output.absolute();out.mkdir(parents=True,exist_ok=True)
    os.environ['F1_INPUT_FORMAT']=a.input_format
    if a.input:os.environ['F1_INPUT_PATH']=str(a.input.absolute())
    os.environ['PYSPARK_PYTHON']=sys.executable
    os.environ['PYSPARK_DRIVER_PYTHON']=sys.executable
    os.environ.setdefault('SPARK_LOCAL_IP','127.0.0.1')
    os.environ.setdefault('PYSPARK_SUBMIT_ARGS','--master local[2] pyspark-shell')
    started=time.perf_counter()
    run=dict(task=a.task,source=a.input_format,input=str(a.input),status='running',method='original team baseline; known methodological limitations NOT corrected')
    run['validated']=a.validated
    if a.validated:run['method']='validated variant; see docs/method-validation.md'
    run['runtime_sha256']=hashlib.sha256((ROOT/'data_processor/runtime.py').read_bytes()).hexdigest()
    (out/'run.json').write_text(json.dumps(run,indent=2),encoding='utf-8')
    try:
        if a.task=='1':
            from data_processor.task1_iichn.tyre_wear_spark import build_laps_spark
            from data_processor.task1_iichn.tyre_wear import clean_laps,degradation
            laps=build_laps_spark();clean=clean_laps(laps);deg=degradation(clean)
            laps.to_csv(out/'laps_all.csv',index=False);clean.to_csv(out/'laps_clean.csv',index=False);deg.to_csv(out/'degradation.csv',index=False)
            run.update(laps=len(laps),clean_laps=len(clean),stints=len(deg),medians=deg.groupby('Compound')[['DegSecPerLap','SpeedKmhPerLap']].median().to_dict())
        else:
            relative={'2':'2/task2_spark.py','3':'3/spark_processor.py','4':'4/task4_spark.py','5':'5/task5_spark.py'}[a.task]
            spec=importlib.util.spec_from_file_location('analytical_task',ROOT/'data_processor'/relative)
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            module.REPORTS_DIR=str(out)
            for attr,name in [('STYLE_FILE_PATH','driver_style.csv'),('CORNERS_FILE_PATH','corners.csv'),('LAPS_FILE_PATH','fastest_laps.csv'),('PAIRS_FILE_PATH','pairs_summary.csv'),('AGG_FILE_PATH','aggregated_features.csv'),('TRACK_FEATURES_PATH','track_features.csv')]:
                if hasattr(module,attr):setattr(module,attr,str(out/name))
            if a.task=='3':module.CURRENT_DIR=str(out)
            sys.argv=[str(spec.origin)]
            if a.task=='3':module.run_task3_spark()
            else:module.main()
        run['status']='complete'
    except Exception as exc:
        run.update(status='failed',error=str(exc));raise
    finally:
        run['seconds']=time.perf_counter()-started
        (out/'run.json').write_text(json.dumps(run,indent=2),encoding='utf-8')


if __name__=='__main__':main()
