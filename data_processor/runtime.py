"""Shared input configuration. MongoDB remains the default; Parquet is an offline replay mode."""
import os
import glob
from pathlib import Path
import pyspark
from pyspark.sql import SparkSession


def create_spark(name):
    if os.name=='nt':
        os.environ.setdefault('HADOOP_HOME',str(Path(__file__).absolute().parents[1]/'hadoop'))
    builder=(SparkSession.builder.appName(name).master(os.getenv('F1_SPARK_MASTER','local[2]'))
             .config('spark.driver.memory',os.getenv('F1_SPARK_MEMORY','2g'))
             .config('spark.sql.shuffle.partitions',os.getenv('F1_SPARK_PARTITIONS','16'))
             .config('spark.sql.ansi.enabled','false'))
    if os.getenv('F1_SPARK_IVY'):
        builder=builder.config('spark.jars.ivy',os.environ['F1_SPARK_IVY'])
    if os.getenv('F1_INPUT_FORMAT','mongodb')=='mongodb':
        major=int(pyspark.__version__.split('.')[0])
        package='org.mongodb.spark:mongo-spark-connector_'+('2.13:11.1.0' if major>=4 else '2.12:10.7.0')
        scala='2.13' if major>=4 else '2.12'
        local_jars=(glob.glob(os.path.expanduser(f'~/.ivy2*/jars/*mongo-spark-connector_{scala}*.jar'))
                    +glob.glob(os.path.expanduser('~/.ivy2*/jars/org.mongodb_*.jar')))
        if len(local_jars)>=5:
            cp=os.pathsep.join(p.replace('\\','/') for p in local_jars)
            os.environ['PYSPARK_SUBMIT_ARGS']=f'--driver-class-path "{cp}" --driver-memory {os.getenv("F1_SPARK_MEMORY","2g")} pyspark-shell'
        else:
            builder=builder.config('spark.jars.packages',package)
        builder=(builder.config('spark.mongodb.read.connection.uri',os.getenv('F1_MONGO_URI','mongodb://localhost:27017/'))
                 .config('spark.mongodb.read.database',os.getenv('F1_MONGO_DB','f1_database'))
                 .config('spark.mongodb.read.collection',os.getenv('F1_MONGO_COLLECTION','telemetry')))
    spark=builder.getOrCreate()
    print('Configured telemetry source:',os.getenv('F1_INPUT_FORMAT','mongodb'),os.getenv('F1_INPUT_PATH',''),flush=True)
    spark.sparkContext.setLogLevel('ERROR')
    return spark


def read_telemetry(spark):
    mode=os.getenv('F1_INPUT_FORMAT','mongodb')
    if mode=='parquet':
        path=os.environ['F1_INPUT_PATH']
        return spark.read.parquet(os.path.join(path,'*.parquet') if os.path.isdir(path) else path)
    if mode!='mongodb':
        raise ValueError('F1_INPUT_FORMAT must be mongodb or parquet')
    return (spark.read.format('mongodb').option('sampleSize',1000)
            .option('partitioner.options.chunkSize','512').option('partitioner.options.samplesPerPartition','10').load())
