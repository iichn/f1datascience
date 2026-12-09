import os
import re
import pandas as pd
from pymongo import MongoClient

# --- НАСТРОЙКИ ---
MONGO_URI = "mongodb://localhost:27017/"
DB_NAME = "f1_database"
COLLECTION_NAME = "telemetry"

OUTPUT_FOLDER = "data/exported_telemetry"  # Куда сохранять CSV (можно указать "data/raw_telemetry")
CHUNK_SIZE = 50_000                        # Размер пачки для записи (чтобы не забивать RAM)

# Опциональные фильтры: поставь None, если хочешь выгрузить ВООБЩЕ ВСЁ
FILTER_YEAR = None       # Например: 2022 или None (все годы)
FILTER_SESSION = None     # Например: "R", "Q" или None (все сессии)


def _clean_name(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_]", "", str(name).replace(" ", "_"))


def export_mongo_to_csv(filter_year=FILTER_YEAR, filter_session=FILTER_SESSION):
    print("1. Подключение к MongoDB...")
    client = MongoClient(MONGO_URI)
    collection = client[DB_NAME][COLLECTION_NAME]

    current_dir = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.path.join(current_dir, OUTPUT_FOLDER)
    os.makedirs(out_dir, exist_ok=True)

    # Получаем уникальные годы/сессии/этапы быстро через твой составной индекс
    years = [filter_year] if filter_year is not None else sorted(
        [y for y in collection.distinct("Year") if y is not None]
    )

    total_files = 0
    for year in years:
        sessions = sorted([s for s in collection.distinct("Session", {"Year": year}) if s is not None])
        if filter_session is not None:
            sessions = [s for s in sessions if s == filter_session]

        for session in sessions:
            gps = sorted([
                g for g in collection.distinct("GrandPrix", {"Year": year, "Session": session})
                if g is not None
            ])
            print(f"\nНайдено этапов для {year} ({session}): {len(gps)}")

            for gp in gps:
                filename = f"{year}_{_clean_name(gp)}_{session}_telemetry.csv"
                out_path = os.path.join(out_dir, filename)
                tmp_path = out_path + ".tmp"

                if os.path.exists(out_path):
                    print(f"  [Пропуск] {filename} уже существует.")
                    continue

                print(f"  Выгрузка {filename}...", end=" ", flush=True)

                # Запрос к базе (поле _id сразу исключаем)
                query = {"Year": year, "Session": session, "GrandPrix": gp}
                cursor = collection.find(query, {"_id": 0}).batch_size(CHUNK_SIZE)

                batch = []
                first_chunk = True
                columns = None
                total_rows = 0

                for doc in cursor:
                    batch.append(doc)
                    if len(batch) >= CHUNK_SIZE:
                        df_chunk = pd.DataFrame(batch)
                        if first_chunk:
                            columns = df_chunk.columns
                        else:
                            df_chunk = df_chunk.reindex(columns=columns)

                        df_chunk.to_csv(tmp_path, mode="w" if first_chunk else "a", index=False, header=first_chunk)
                        total_rows += len(batch)
                        first_chunk = False
                        batch.clear()

                # Дописываем остаток пачки
                if batch:
                    df_chunk = pd.DataFrame(batch)
                    if not first_chunk:
                        df_chunk = df_chunk.reindex(columns=columns)
                    df_chunk.to_csv(tmp_path, mode="w" if first_chunk else "a", index=False, header=first_chunk)
                    total_rows += len(batch)

                cursor.close()

                if os.path.exists(tmp_path):
                    os.replace(tmp_path, out_path)
                    size_mb = os.path.getsize(out_path) / (1024 * 1024)
                    print(f"готово ({total_rows:,} строк, {size_mb:.1f} МБ)")
                    total_files += 1
                else:
                    print("пусто, пропущено.")

    client.close()
    print(f"\nВыгрузка завершена! Сохранено файлов: {total_files} в папку '{out_dir}'")


if __name__ == "__main__":
    export_mongo_to_csv()