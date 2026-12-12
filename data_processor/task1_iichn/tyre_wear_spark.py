import os
import sys
import glob
import pyspark

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, "..", ".."))
import sys
sys.path.insert(0, PROJECT_ROOT)
from data_processor.runtime import create_spark, read_telemetry

# Настройка Hadoop для Windows
HADOOP_HOME = os.path.join(PROJECT_ROOT, "hadoop")
os.environ["HADOOP_HOME"] = HADOOP_HOME
os.environ["hadoop.home.dir"] = HADOOP_HOME
os.environ["PATH"] += os.pathsep + os.path.join(HADOOP_HOME, "bin")

os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)

from pyspark.sql import SparkSession, Window, functions as F

# --- НАСТРОЙКИ MONGODB ---
MONGO_URI = "mongodb://localhost:27017/"
MONGO_DB = "f1_database"
MONGO_COLLECTION = "telemetry"


def build_laps_spark():
    spark = create_spark("F1_Replay_Task1")

    print(f"2. Чтение гонок (Session == 'R') из MongoDB ({MONGO_URI}{MONGO_DB}.{MONGO_COLLECTION})...")
    raw = (
        read_telemetry(spark)
        .filter(F.col("Session") == "R")
        .select(
            "Year", "GrandPrix", "Driver", "LapNumber", "Team", "Compound",
            "TyreLife", "Stint", "LapTime_Sec", "Speed", "Throttle", "TrackTemp", "TrackStatus"
        )
    )

    green = F.coalesce(F.col("TrackStatus").cast("double").cast("int") == 1, F.lit(False)).cast("int")
    laps = raw.groupBy("Year", "GrandPrix", "Driver", "LapNumber").agg(
        F.first("Team").alias("Team"),
        F.first("Compound").alias("Compound"),
        F.first("TyreLife").alias("TyreLife"),
        F.first("Stint").alias("Stint"),
        F.first("LapTime_Sec").alias("LapTime"),
        F.avg("Speed").alias("AvgSpeed"),
        F.max("Speed").alias("MaxSpeed"),
        F.avg((F.col("Throttle") >= 99).cast("double")).alias("FullThrottle"),
        F.first("TrackTemp").alias("TrackTemp"),
        (F.min(green) == 1).alias("Green"),
    )

    w = Window.partitionBy("Year", "GrandPrix", "Driver", "Stint")
    laps = laps.withColumn(
        "InOut",
        (F.col("LapNumber") == F.min("LapNumber").over(w)) | (F.col("LapNumber") == F.max("LapNumber").over(w)),
    )

    pdf = laps.toPandas()
    spark.sparkContext.setLogLevel("OFF")
    spark.stop()
    return pdf