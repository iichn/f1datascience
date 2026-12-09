import os
import re
import glob
import json
import multiprocessing
import pandas as pd
from pymongo import MongoClient
from kafka import KafkaProducer, KafkaConsumer

# --- НАСТРОЙКИ ---
DATA_FOLDER = "data/raw_telemetry"
DB_NAME = "f1_database"
COLLECTION_NAME = "telemetry"
MONGO_URI = "mongodb://localhost:27017/"

# --- ФИЛЬТРЫ (поставь None, если нужно выгрузить всё) ---
FILTER_YEAR = 2022     # Например: 2021, 2022 или None (все годы)
FILTER_SESSION = "R"   # Например: "R", "Q" или None (все сессии)

KAFKA_SERVERS = ["localhost:9092"]
KAFKA_TOPIC = "f1_telemetry_batch"
KAFKA_MSG_ROWS = 250
MONGO_BATCH_SIZE = 5000


def file_matches_filters(filename: str, filter_year, filter_session) -> bool:
    """Проверяет, подходит ли имя файла под заданные год и тип сессии."""
    if filter_year is not None:
        if not re.search(rf"(?:^|_){re.escape(str(filter_year))}(?:_|\.)", filename):
            return False

    if filter_session is not None:
        session_str = re.escape(str(filter_session))
        if not re.search(rf"_{session_str}(?:_telemetry)?\.csv$", filename, re.IGNORECASE):
            return False

    return True


def consume_kafka_to_mongo(stop_event):
    """Отдельный процесс Consumer: читает пачки из Kafka и пишет в MongoDB."""
    client = MongoClient(MONGO_URI)
    collection = client[DB_NAME][COLLECTION_NAME]

    consumer = KafkaConsumer(
        KAFKA_TOPIC,
        bootstrap_servers=KAFKA_SERVERS,
        auto_offset_reset="earliest",
        enable_auto_commit=True,
        group_id="f1_mongo_fast_group",
        value_deserializer=lambda v: json.loads(v.decode("utf-8")),
    )

    batch = []
    total_inserted = 0
    empty_polls = 0

    print(f"[Consumer] Слушаем топик '{KAFKA_TOPIC}'...")

    while True:
        records_dict = consumer.poll(timeout_ms=1000, max_records=50)

        if records_dict:
            empty_polls = 0
            for messages in records_dict.values():
                for msg in messages:
                    if isinstance(msg.value, list):
                        batch.extend(msg.value)
                    else:
                        batch.append(msg.value)

            if len(batch) >= MONGO_BATCH_SIZE:
                collection.insert_many(batch)
                total_inserted += len(batch)
                batch.clear()
                if total_inserted % 250_000 == 0:
                    print(f"  [Consumer] В MongoDB записано: {total_inserted:,} строк...")
        else:
            empty_polls += 1
            if stop_event.is_set() and empty_polls >= 3:
                break

    if batch:
        collection.insert_many(batch)
        total_inserted += len(batch)

    consumer.close()
    client.close()
    print(f"[Consumer] Готово! Всего записано в MongoDB: {total_inserted:,} строк.")


def import_telemetry_via_kafka(filter_year=FILTER_YEAR, filter_session=FILTER_SESSION):
    """Процесс Producer: читает отфильтрованные CSV и отправляет микро-пачками в Kafka."""
    current_dir = os.path.dirname(os.path.abspath(__file__))
    target_dir = os.path.join(current_dir, DATA_FOLDER)
    all_csv_files = sorted(glob.glob(os.path.join(target_dir, "*.csv")))

    if not all_csv_files:
        print(f"В папке {target_dir} не найдено ни одного CSV файла.")
        return

    # Отбираем только нужные файлы по фильтрам
    csv_files = [
        f for f in all_csv_files
        if file_matches_filters(os.path.basename(f), filter_year, filter_session)
    ]

    print(f"Активные фильтры -> Год: {filter_year or 'Все'} | Сессия: {filter_session or 'Все'}")
    print(f"Найдено подходящих файлов: {len(csv_files)} из {len(all_csv_files)}.")

    if not csv_files:
        print("Нет файлов, подходящих под выбранные фильтры.")
        return

    print("1. Подключение Kafka Producer...")
    producer = KafkaProducer(
        bootstrap_servers=KAFKA_SERVERS,
        linger_ms=20,
        batch_size=131072,
    )
    producer.partitions_for(KAFKA_TOPIC)

    # Запускаем Consumer в ОТДЕЛЬНОМ процессе (на другом ядре CPU)
    stop_event = multiprocessing.Event()
    consumer_proc = multiprocessing.Process(
        target=consume_kafka_to_mongo, args=(stop_event,)
    )
    consumer_proc.start()

    print("Начинаем отправку...\n")

    for idx, file_path in enumerate(csv_files, start=1):
        filename = os.path.basename(file_path)
        print(f"[Producer {idx}/{len(csv_files)}] Отправка {filename}...")
        sent_in_file = 0

        for chunk in pd.read_csv(file_path, chunksize=KAFKA_MSG_ROWS):
            if chunk.empty:
                continue
            payload = chunk.to_json(orient="records").encode("utf-8")
            producer.send(KAFKA_TOPIC, value=payload)
            sent_in_file += len(chunk)

        producer.flush()
        print(f"  -> Отправлено: {sent_in_file:,} строк.")

    producer.close()
    print("\n[Producer] Все файлы отправлены! Ждем, пока Consumer допишет остаток...")

    stop_event.set()
    consumer_proc.join()

    print("\nСоздание индексов в MongoDB...")
    client = MongoClient(MONGO_URI)
    collection = client[DB_NAME][COLLECTION_NAME]
    collection.create_index([
        ("Year", 1),
        ("Session", 1),
        ("GrandPrix", 1)
    ])
    total_docs = collection.count_documents({})
    print(f"Готово! Всего документов в '{COLLECTION_NAME}': {total_docs:,}")
    client.close()


if __name__ == "__main__":
    import_telemetry_via_kafka()