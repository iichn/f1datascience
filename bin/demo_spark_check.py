"""Compare real MongoDB Spark aggregation with the source CSV reference."""
import argparse
import json
import os
from pathlib import Path
import sys
import time
import numpy as np
import pandas as pd
ROOT=Path(__file__).absolute().parents[1];sys.path.insert(0,str(ROOT))
from data_processor.runtime import create_spark,read_telemetry
from pyspark.sql import functions as F

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--output',type=Path,required=True)
a=p.parse_args()
os.environ['F1_INPUT_FORMAT']='mongodb'
os.environ.setdefault('F1_MONGO_URI','mongodb://127.0.0.1:27018/')
os.environ.setdefault('F1_MONGO_DB','f1_demo')
os.environ.setdefault('F1_MONGO_COLLECTION','telemetry')
os.environ.setdefault('PYSPARK_PYTHON',sys.executable)
os.environ.setdefault('PYSPARK_DRIVER_PYTHON',sys.executable)
os.environ.setdefault('SPARK_LOCAL_IP','127.0.0.1')
started=time.perf_counter();spark=create_spark('F1_Demo_Kafka_Mongo_Spark')
try:
    raw=read_telemetry(spark)
    keys=['Year','Session','GrandPrix','Driver']
    actual=raw.groupBy(*keys).agg(F.count('*').alias('count'),F.avg('Speed').alias('mean')).toPandas()
    expected=pd.read_csv(a.output/'reference_aggregation.csv')
    check=expected.merge(actual,on=keys,how='outer',suffixes=('_csv','_spark'),indicator=True,validate='one_to_one')
    assert (check['_merge']=='both').all(),'Group mismatch'
    assert (check['count_csv']==check['count_spark']).all(),'Row count mismatch'
    assert np.allclose(check.mean_csv,check.mean_spark,rtol=0,atol=1e-8),'Mean speed mismatch'
    ingestion=json.loads((a.output/'ingestion.json').read_text())
    assert int(actual['count'].sum())==ingestion['expected_unique_rows'],'Unexpected MongoDB documents'
    actual.to_csv(a.output/'spark_aggregation.csv',index=False)
    report=dict(status='passed',rows=int(actual['count'].sum()),groups=len(actual),
        count_and_mean_match_csv=True,source='real MongoDB Spark connector; no Parquet',
        spark_version=spark.version,seconds=time.perf_counter()-started)
    (a.output/'spark_check.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report,indent=2))
finally:spark.stop()
