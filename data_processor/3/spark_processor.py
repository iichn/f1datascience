import os
import sys
import glob
import time
import pyspark

# --- 1. АВТОМАТИЧЕСКАЯ НАСТРОЙКА ПУТЕЙ ---
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, "..", ".."))
import sys
sys.path.insert(0, PROJECT_ROOT)
from data_processor.runtime import create_spark, read_telemetry

# --- 2. НАСТРОЙКА HADOOP (ДЛЯ WINDOWS) ---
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


def run_task3_spark():
    start_time = time.perf_counter()

    spark = create_spark("F1_Replay_Task3")

    print("Reading configured telemetry source...")
    df = (
        read_telemetry(spark)
        .select("Year", "GrandPrix", "Session", "Driver", "LapNumber",
                "Distance", "Speed", "RPM", "TrackStatus", "Brake")
    )

    # 2. The Math (Window Functions)
    windowSpec = Window.partitionBy("Year", "GrandPrix", "Session", "Driver", "LapNumber").orderBy("Distance")

    df = df.withColumn("Prev_Speed", F.lag("Speed").over(windowSpec))
    df = df.withColumn("Speed_Diff", F.col("Speed") - F.col("Prev_Speed"))

    df = df.withColumn("Prev_RPM", F.lag("RPM").over(windowSpec))
    df = df.withColumn("RPM_Diff", F.col("RPM") - F.col("Prev_RPM"))

    # 3. Find Anomalies (Threshold)
    anomalies = df.filter(
        (F.col("TrackStatus").cast("double").cast("int") == 1) &
        (F.col("Speed") > 0) &
        ((F.col("Speed_Diff") < -50) | (F.col("RPM_Diff") < -4000))
    )

    # 4. THE HYBRID UPGRADE: Contextual Classification
    anomalies = anomalies.withColumn(
        "Anomaly_Reason",
        F.when(
            (F.col("Speed_Diff") < -50) &
            ((F.col("Brake").isNull()) | (F.col("Brake").cast("boolean") == False)),
            "Phantom Braking (Tech Failure)"
        ).otherwise("Heavy Braking / Lock-up")
    ).cache()

    print(f"Found {anomalies.count()} total anomalies!")

    # 5. Save to CSV
    output_path = os.path.join(CURRENT_DIR, "task3_full_season_anomalies.csv")
    anomalies.toPandas().to_csv(output_path, index=False)
    print(f"Saved results to {output_path}")

    elapsed = time.perf_counter() - start_time
    print(f"Время выполнения: {elapsed:.2f} сек ({elapsed / 60:.2f} мин)")
    spark.sparkContext.setLogLevel("OFF")
    spark.stop()


if __name__ == "__main__":
    run_task3_spark()