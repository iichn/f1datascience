import os
import sys
import glob
import time
import pyspark

# --- 1. АВТОМАТИЧЕСКАЯ НАСТРОЙКА ПУТЕЙ ---
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, "..", ".."))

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

    spark_major = int(pyspark.__version__.split(".")[0])
    scala_ver = "2.13" if spark_major >= 4 else "2.12"
    mongo_package = (
        f"org.mongodb.spark:mongo-spark-connector_{scala_ver}:11.1.0"
        if spark_major >= 4
        else f"org.mongodb.spark:mongo-spark-connector_{scala_ver}:10.7.0"
    )
    local_jars = (
        glob.glob(os.path.expanduser(f"~/.ivy2*/jars/*mongo-spark-connector_{scala_ver}*.jar"))
        + glob.glob(os.path.expanduser("~/.ivy2*/jars/org.mongodb_*.jar"))
    )

    print(f"Starting Spark {pyspark.__version__} Session with MongoDB...")
    builder = (
        SparkSession.builder
        .master("local[2]")
        .appName("task3_anomaly_detection_mongo")
        .config("spark.driver.memory", "2g")
        .config("spark.sql.shuffle.partitions", "64")
        .config("spark.sql.ansi.enabled", "false")
        .config("spark.mongodb.read.connection.uri", MONGO_URI)
        .config("spark.mongodb.read.database", MONGO_DB)
        .config("spark.mongodb.read.collection", MONGO_COLLECTION)
    )
    if len(local_jars) >= 5:
        cp = os.pathsep.join(p.replace("\\", "/") for p in local_jars)
        os.environ["PYSPARK_SUBMIT_ARGS"] = f'--driver-class-path "{cp}" --driver-memory 2g pyspark-shell'
    else:
        builder = builder.config("spark.jars.packages", mongo_package)

    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")

    print(f"Loading telemetry from MongoDB ({MONGO_URI}{MONGO_DB}.{MONGO_COLLECTION})...")
    df = (
        spark.read.format("mongodb")
        .option("sampleSize", 1000)
        .option("partitioner.options.chunkSize", "512")
        .option("partitioner.options.samplesPerPartition", "10")
        .load()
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