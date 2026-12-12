import os
import json
import glob
import time
import pyspark
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
import numpy as np

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, "..", ".."))
import sys
sys.path.insert(0, PROJECT_ROOT)
from data_processor.runtime import create_spark, read_telemetry

HADOOP_HOME = os.path.join(PROJECT_ROOT, "hadoop")
os.environ["HADOOP_HOME"] = HADOOP_HOME
os.environ["hadoop.home.dir"] = HADOOP_HOME
os.environ["PATH"] += os.pathsep + os.path.join(HADOOP_HOME, "bin")

from pyspark.sql import SparkSession
from pyspark.sql.functions import col, avg, first, sum, count, when
from pyspark.ml.feature import VectorAssembler, StandardScaler
from pyspark.ml.clustering import KMeans
from pyspark.ml.evaluation import ClusteringEvaluator
from pyspark.ml import Pipeline

# --- ПУТИ И НАСТРОЙКИ MONGODB ---
MONGO_URI = "mongodb://localhost:27017/"
MONGO_DB = "f1_database"
MONGO_COLLECTION = "telemetry"

REPORTS_DIR = os.path.join(CURRENT_DIR, "reports")
TRACK_FEATURES_PATH = os.path.join(PROJECT_ROOT, "data", "task4_track_features.csv")


def main():
    start_time = time.perf_counter()
    os.makedirs(REPORTS_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(TRACK_FEATURES_PATH), exist_ok=True)

    spark = create_spark("F1_Replay_Task4")

    print(f"2. Чтение телеметрии из MongoDB ({MONGO_URI}{MONGO_DB}.{MONGO_COLLECTION})...")
    raw_df = (
        read_telemetry(spark)
        .select("Year","Session","Driver","LapNumber","GrandPrix", "LapTime_Sec", "Speed", "Brake", "Throttle", "IsAccurate","Deleted","PitInTime","PitOutTime","TrackStatus")
    )

    print("3. Фильтрация чистых кругов (исключаем пит-стопы и круги за Safety Car)...")
    validated = os.getenv('F1_VALIDATED') == '1'
    if validated:
        raw_df = raw_df.filter((col('Session') == 'R') & (col('IsAccurate') == True) &
            (col('Deleted') == False) & col('PitInTime').isNull() & col('PitOutTime').isNull() &
            (col('TrackStatus').cast('double') == 1))
        raw_df = raw_df.withColumn('GrandPrix',when(col('GrandPrix')=='Styrian Grand Prix','Austrian Grand Prix').otherwise(col('GrandPrix')))
    clean_df = raw_df.filter(
        col("LapTime_Sec").isNotNull() &
        (col("LapTime_Sec") > 60) &
        (col("LapTime_Sec") < 150)
    )

    print("4. Агрегация признаков по трассам...")
    if validated:
        clean_df = raw_df.filter(col('LapTime_Sec').isNotNull())
        # Equal lap weights within circuit-season, then equal season weights.
        clean_df = clean_df.groupBy('Year','GrandPrix','Driver','LapNumber').agg(
            avg('Speed').alias('Speed'),avg(col('Brake').cast('double')).alias('BrakeValue'),
            avg((col('Throttle') >= 98).cast('double')).alias('FullThrottleValue'))
        clean_df = clean_df.groupBy('Year','GrandPrix').agg(avg('Speed').alias('Speed'),
            avg('BrakeValue').alias('BrakeValue'),avg('FullThrottleValue').alias('FullThrottleValue'))
    if not validated:
        track_df = clean_df.groupBy("GrandPrix").agg(
            avg("Speed").alias("AvgSpeed"),
            (sum(when(col("Brake").cast("boolean"), 1).otherwise(0)) / count("*") * 100).alias("BrakeRatio"),
            (sum(when(col("Throttle") == 100, 1).otherwise(0)) / count("*") * 100).alias("FullThrottleRatio")
        ).dropna().cache()

    if validated:
        track_df = clean_df.groupBy('GrandPrix').agg(avg('Speed').alias('AvgSpeed'),
            (avg('BrakeValue')*100).alias('BrakeRatio'),(avg('FullThrottleValue')*100).alias('FullThrottleRatio')).dropna().cache()
    pandas_track_df = track_df.toPandas()
    print(f"-> Агрегировано трасс: {len(pandas_track_df)}")
    print(pandas_track_df.head())

    if pandas_track_df.empty:
        print("ОШИБКА: Не удалось получить данные по трассам из MongoDB!")
        spark.sparkContext.setLogLevel("OFF")
        spark.stop()
        return

    pandas_track_df.to_csv(TRACK_FEATURES_PATH, index=False)
    print(f"-> Признаки трасс сохранены: {TRACK_FEATURES_PATH}")

    print("\n5. Подготовка данных для K-Means (масштабирование)...")
    feature_cols = ["AvgSpeed", "BrakeRatio", "FullThrottleRatio"]

    assembler = VectorAssembler(inputCols=feature_cols, outputCol="raw_features")
    scaler = StandardScaler(inputCol="raw_features", outputCol="features", withStd=True, withMean=True)

    prep_pipeline = Pipeline(stages=[assembler, scaler])
    prep_model = prep_pipeline.fit(track_df)
    scaled_df = prep_model.transform(track_df).cache()

    print("\n6. Поиск оптимального k (Elbow Method + Silhouette)...")
    evaluator = ClusteringEvaluator(featuresCol="features", metricName="silhouette", distanceMeasure="squaredEuclidean")

    results = []
    for k in range(2, 7):
        kmeans = KMeans(featuresCol="features", k=k, seed=42, maxIter=100)
        model = kmeans.fit(scaled_df)
        predictions = model.transform(scaled_df)
        silhouette = evaluator.evaluate(predictions)
        wssse = model.summary.trainingCost
        results.append((k, wssse, silhouette))
        print(f"  k={k}: WSSSE={wssse:.2f}, Silhouette={silhouette:.3f}")

    best_k = max(results,key=lambda r:r[2])[0] if validated else 4
    print(f"\n-> Оптимальное k по Silhouette: {best_k}")

    print(f"\n7. Обучение финальной модели K-Means (k={best_k})...")
    final_kmeans = KMeans(featuresCol="features", k=best_k, seed=42, maxIter=100)
    final_model = final_kmeans.fit(scaled_df)
    clustered_df = final_model.transform(scaled_df)

    pandas_clustered = clustered_df.select("GrandPrix", "AvgSpeed", "BrakeRatio", "FullThrottleRatio", "prediction") \
        .withColumnRenamed("prediction", "Cluster") \
        .toPandas()

    clustered_path = os.path.join(REPORTS_DIR, "track_clusters.csv")
    pandas_clustered.to_csv(clustered_path, index=False)
    with open(os.path.join(REPORTS_DIR, "metrics.json"), "w", encoding="utf-8") as f:
        json.dump(dict(selected_k=best_k,selection="highest silhouette among k=2..6" if validated else "fixed original value, NOT automatic silhouette optimum",
                       candidates=[dict(k=k,wssse=w,silhouette=s) for k,w,s in results],
                       grand_prix_groups=len(pandas_clustered)), f, indent=2)

    print(f"-> Результаты кластеризации сохранены: {clustered_path}")

    print("\n" + "=" * 60)
    print("ИНТЕРПРЕТАЦИЯ КЛАСТЕРОВ (средние значения признаков)")
    print("=" * 60)
    cluster_means = pandas_clustered.groupby("Cluster")[feature_cols].mean()
    print(cluster_means.round(2))
    print("\nТрассы по кластерам:")
    for cluster_id in sorted(pandas_clustered["Cluster"].unique()):
        tracks = pandas_clustered[pandas_clustered["Cluster"] == cluster_id]["GrandPrix"].tolist()
        print(f"  Кластер {cluster_id}: {', '.join(tracks)}")

    print("\n8. Построение графиков...")

    plt.figure(figsize=(8, 5))
    ks = [r[0] for r in results]
    wssse_vals = [r[1] for r in results]
    plt.plot(ks, wssse_vals, marker='o', linestyle='-', color='steelblue')
    plt.title("Метод локтя для выбора k")
    plt.xlabel("Количество кластеров (k)")
    plt.ylabel("WSSSE (внутрикластерная сумма квадратов)")
    plt.grid(True, linestyle=':', alpha=0.6)
    plt.tight_layout()
    plt.savefig(os.path.join(REPORTS_DIR, "task4_elbow.png"), dpi=300)

    plt.figure(figsize=(10, 7))
    palette = sns.color_palette("husl", best_k)
    for cluster_id in sorted(pandas_clustered["Cluster"].unique()):
        subset = pandas_clustered[pandas_clustered["Cluster"] == cluster_id]
        plt.scatter(subset["AvgSpeed"], subset["BrakeRatio"],
                    label=f"Кластер {cluster_id}", s=100, alpha=0.8,
                    color=palette[cluster_id])
        for _, row in subset.iterrows():
            plt.annotate(row["GrandPrix"][:15], (row["AvgSpeed"], row["BrakeRatio"]),
                         fontsize=7, alpha=0.7, xytext=(3, 3), textcoords='offset points')

    plt.title(f"Кластеризация трасс F1 (k={best_k})\nПризнаки: средняя скорость, доля торможений, доля полного газа")
    plt.xlabel("Средняя скорость (км/ч)")
    plt.ylabel("Доля замеров с нажатым тормозом (%)")
    plt.legend()
    plt.grid(True, linestyle=':', alpha=0.6)
    plt.tight_layout()
    plt.savefig(os.path.join(REPORTS_DIR, "task4_scatter.png"), dpi=300)

    fig, axes = plt.subplots(1, 3, figsize=(14, 5))
    for i, col_name in enumerate(feature_cols):
        cluster_means[col_name].plot(kind='bar', ax=axes[i], color=palette[:best_k], edgecolor='black')
        axes[i].set_title(col_name)
        axes[i].set_xlabel("Кластер")
        axes[i].set_ylabel("Среднее значение")
        axes[i].grid(axis='y', linestyle=':', alpha=0.6)
    plt.suptitle("Профили кластеров трасс", fontsize=14)
    plt.tight_layout()
    plt.savefig(os.path.join(REPORTS_DIR, "task4_cluster_profiles.png"), dpi=300)

    elapsed = time.perf_counter() - start_time
    print("Анализ завершён! Графики сохранены в reports/")
    print(f"Время выполнения: {elapsed:.2f} сек ({elapsed / 60:.2f} мин)")
    spark.sparkContext.setLogLevel("OFF")
    spark.stop()


if __name__ == "__main__":
    main()
