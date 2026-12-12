"""Resumable local export of full FastF1 sessions; does not change team code."""
import argparse
import ctypes
import gc
import json
import logging
import msvcrt
import os
from pathlib import Path
import re
import shutil
import time
from datetime import datetime, timezone

import fastf1
import pandas as pd

BASE = Path(__file__).resolve().parents[2]
DATA = BASE / "dataset"
RAW = DATA / "raw_telemetry"
META = DATA / "session_metadata"
MANIFEST = DATA / "manifest.json"
RATE_LIMIT_SEEN = False


class RateLimitObserver(logging.Handler):
    def emit(self, record):
        global RATE_LIMIT_SEEN
        details = self.format(record)
        if "RateLimitExceededError" in details or "429" in record.getMessage():
            RATE_LIMIT_SEEN = True


def wait_for_source_limit():
    global RATE_LIMIT_SEEN
    if RATE_LIMIT_SEEN:
        logging.warning("Source rate limit detected; pausing for 65 minutes before continuing")
        RATE_LIMIT_SEEN = False
        time.sleep(65 * 60)


def now():
    return datetime.now(timezone.utc).isoformat()


def save_manifest(state):
    tmp = MANIFEST.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, MANIFEST)


def atomic_csv(df, path):
    tmp = path.with_suffix(path.suffix + ".tmp")
    df.to_csv(tmp, index=False)
    os.replace(tmp, path)


def export_session(year, event, kind, state):
    round_no = int(event["RoundNumber"])
    name = re.sub(r"[^a-zA-Z0-9_]", "", str(event["EventName"]).replace(" ", "_"))
    stem = f"{year}_Round_{round_no:02d}_{name}_{kind}"
    target = RAW / f"{stem}_telemetry.csv"
    prior = state["sessions"].get(stem, {})
    if prior.get("status") == "complete" and target.exists() and target.stat().st_size == prior.get("bytes"):
        logging.info("SKIP %s (already complete)", stem)
        return True
    if shutil.disk_usage(DATA).free < 15 * 1024**3:
        raise RuntimeError("Less than 15 GiB free: stopping before next session")
    started = time.perf_counter()
    entry = {"status": "running", "started_utc": now(), "year": year,
             "round": round_no, "session": kind, "event": str(event["EventName"])}
    state["sessions"][stem] = entry
    save_manifest(state)
    logging.info("START %s", stem)
    try:
        session = fastf1.get_session(year, round_no, kind)
        session.load(laps=True, telemetry=True, weather=True, messages=True)
        laps = session.laps
        if laps.empty:
            raise RuntimeError("No laps returned")
        meta_dir = META / stem
        meta_dir.mkdir(parents=True, exist_ok=True)
        for attr in ("laps", "weather_data", "results", "race_control_messages", "track_status", "session_status"):
            try:
                value = getattr(session, attr)
                if isinstance(value, pd.DataFrame):
                    atomic_csv(value, meta_dir / f"{attr}.csv")
            except Exception as exc:
                logging.warning("Metadata %s unavailable: %s", attr, exc)
        results = {r.get("Abbreviation"): r for _, r in session.results.iterrows()}
        weather = session.weather_data
        air = weather["AirTemp"].mean() if not weather.empty else None
        track = weather["TrackTemp"].mean() if not weather.empty else None
        rain = bool(weather["Rainfall"].any()) if not weather.empty else None
        tmp = target.with_suffix(".csv.tmp")
        rows, exported, failed, columns = 0, 0, [], None
        # Write lap by lap instead of holding a whole expanded CSV in RAM.
        with tmp.open("w", encoding="utf-8", newline="") as stream:
            for _, lap in laps.iterlaps():
                try:
                    telem = lap.get_telemetry()
                    if telem.empty:
                        raise ValueError("empty telemetry")
                    driver = lap.get("Driver")
                    result = results.get(driver, {})
                    fields = {"Driver": driver, "Team": result.get("TeamName", lap.get("Team")),
                              "LapNumber": lap.get("LapNumber"),
                              "LapTime_Sec": lap["LapTime"].total_seconds() if pd.notna(lap.get("LapTime")) else None,
                              "GridPosition": result.get("GridPosition"), "FinalPosition": result.get("Position"),
                              "Status": result.get("Status"), "Year": year, "GrandPrix": str(event["EventName"]),
                              "Session": kind, "AirTemp": air, "TrackTemp": track, "Rainfall": rain}
                    for key in ("Compound", "TyreLife", "Stint", "TrackStatus", "IsAccurate", "Deleted",
                                "FreshTyre", "PitInTime", "PitOutTime", "LapStartTime"):
                        fields[key] = lap.get(key)
                    for key, value in fields.items():
                        telem[key] = value
                    if columns is None:
                        columns = list(telem.columns)
                    telem.reindex(columns=columns).to_csv(stream, index=False, header=(rows == 0))
                    rows += len(telem)
                    exported += 1
                    if exported % 100 == 0:
                        stream.flush()
                        entry.update(rows_so_far=rows, laps_so_far=exported, progress_utc=now())
                        save_manifest(state)
                        logging.info("%s: %d/%d laps, %s rows", stem, exported, len(laps), f"{rows:,}")
                except Exception as exc:
                    failed.append({"driver": str(lap.get("Driver")), "lap": str(lap.get("LapNumber")), "error": str(exc)})
        if not rows:
            raise RuntimeError("No telemetry rows exported")
        os.replace(tmp, target)
        entry.update(status="complete", finished_utc=now(), seconds=round(time.perf_counter()-started, 2),
                     rows=rows, bytes=target.stat().st_size, laps_total=len(laps), laps_exported=exported,
                     failed_laps=failed, drivers=int(laps["Driver"].nunique()),
                     weather_rows=len(weather), file=str(target.relative_to(DATA)), columns=columns)
        logging.info("DONE %s: %s rows, %.1f MiB, %.1fs, %d failed laps", stem, f"{rows:,}",
                     entry["bytes"]/1024**2, entry["seconds"], len(failed))
        return True
    except Exception as exc:
        entry.update(status="failed", error=str(exc), finished_utc=now())
        logging.exception("FAILED %s", stem)
        return False
    finally:
        save_manifest(state)
        gc.collect()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--years", nargs="+", type=int, default=[2022, 2021])
    parser.add_argument("--sessions", nargs="+", choices=["R", "Q"], default=["R", "Q"])
    parser.add_argument("--rounds", nargs="+", type=int)
    args = parser.parse_args()
    for path in (DATA, RAW, META):
        path.mkdir(parents=True, exist_ok=True)
    # OS lock releases automatically on exit, including crashes; prevent parallel writers.
    lock = (DATA / "download.lock").open("a+b")
    lock.seek(0)
    if not lock.read(1):
        lock.write(b"0")
        lock.flush()
    lock.seek(0)
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        raise SystemExit("Another dataset download is already running")
    (DATA / "download.pid").write_text(str(os.getpid()), encoding="ascii")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(DATA / "download.log", encoding="utf-8"), logging.StreamHandler()])
    logging.getLogger().addHandler(RateLimitObserver())
    cache = BASE / "f1_cache"
    cache.mkdir(parents=True, exist_ok=True)
    fastf1.Cache.enable_cache(str(cache))
    state = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {"created_utc": now(), "sessions": {}}
    state["fastf1_version"] = fastf1.__version__
    state["note"] = "AirTemp/TrackTemp/Rainfall in telemetry are full-session summaries, NOT early-race predictors. Use timestamped weather_data.csv. Complete means export finished; inspect failed_laps and coverage before analysis."
    # Keep the system awake while downloading; display may switch off. No persistent power-plan changes.
    if os.name == "nt":
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    failed = 0
    retry = []
    try:
        for year in args.years:
            schedule = fastf1.get_event_schedule(year)
            events = schedule[schedule["RoundNumber"] > 0]
            if args.rounds:
                events = events[events["RoundNumber"].isin(args.rounds)]
            for kind in args.sessions:
                for _, event in events.iterrows():
                    wait_for_source_limit()
                    if not export_session(year, event, kind, state):
                        failed += 1
                        retry.append((year, event, kind))
                    time.sleep(2)
        # One bounded retry pass: completed sessions are never downloaded again.
        if retry:
            logging.info("Retrying %d failed sessions after a 60-second pause", len(retry))
            time.sleep(60)
            for year, event, kind in retry:
                wait_for_source_limit()
                if export_session(year, event, kind, state):
                    failed -= 1
                time.sleep(2)
        logging.info("RUN FINISHED: %d failed sessions in this run. See manifest.json for coverage.", failed)
    finally:
        if os.name == "nt":
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        lock.close()
    return int(failed > 0)


if __name__ == "__main__":
    raise SystemExit(main())
