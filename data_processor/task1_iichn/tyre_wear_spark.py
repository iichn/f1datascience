import os
import sys
import glob
import pyspark

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, "..", ".."))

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
    spark_major = int(pyspark.__version__.split(".")[0])
    scala_ver = "2.13" if spark_major >= 4 else "2.12"
    mongo_package = (
        f"org.mongodb.spark:mongo-spark-connector_{scala_ver}:11.1.0"
        if spark_major >= 4
        else f"org.mongodb.spark:mongo-spark-connector_{scala_ver}:10.7.0"
    )

    # Если драйверы MongoDB уже скачаны в ~/.ivy2*, подключаем их напрямую:
    # тогда Spark не копирует jar-файлы в Temp и ошибка ShutdownHookManager исчезает.
    local_jars = (
        glob.glob(os.path.expanduser(f"~/.ivy2*/jars/*mongo-spark-connector_{scala_ver}*.jar"))
        + glob.glob(os.path.expanduser("~/.ivy2*/jars/org.mongodb_*.jar"))
    )

    print(f"1. Инициализация Apache Spark {pyspark.__version__} с коннектором MongoDB...")
    builder = (
        SparkSession.builder
        .master("local[2]")
        .appName("task1_tyre_wear_mongo")
        .config("spark.driver.memory", "2g")
        .config("spark.sql.shuffle.partitions", "8")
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

    print(f"2. Чтение гонок (Session == 'R') из MongoDB ({MONGO_URI}{MONGO_DB}.{MONGO_COLLECTION})...")
    raw = (
        spark.read.format("mongodb")
        .option("sampleSize", 1000)
        .option("partitioner.options.chunkSize", "512")
        .option("partitioner.options.samplesPerPartition", "10")
        .load()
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