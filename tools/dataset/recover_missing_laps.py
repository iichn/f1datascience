"""Recover omitted laps without optional driver-ahead channels; originals stay intact."""
import json
from pathlib import Path
import logging
import traceback
import fastf1
import pandas as pd

BASE = Path(__file__).resolve().parents[2]
DATA = BASE / 'dataset'
OUT = DATA / 'recovered_telemetry'


def main():
    OUT.mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, handlers=[logging.FileHandler(OUT/'recovery.log', encoding='utf-8'), logging.StreamHandler()])
    fastf1.Cache.enable_cache(str(BASE/'f1_cache'))
    fastf1.Cache.offline_mode(True)
    manifest = json.loads((DATA/'manifest.json').read_text(encoding='utf-8'))
    report = []
    for stem, info in manifest['sessions'].items():
        if not info.get('failed_laps'):
            continue
        s = fastf1.get_session(info['year'], info['round'], info['session'])
        s.load(laps=True, telemetry=True, weather=True, messages=True)
        for err in info['failed_laps']:
            record = dict(session=stem, driver=err['driver'], lap=err['lap'], original_error=err['error'])
            try:
                lap = s.laps[(s.laps.Driver == err['driver']) & (s.laps.LapNumber == float(err['lap']))].iloc[0]
                car = lap.get_car_data(pad=1, pad_side='both').add_distance().add_relative_distance()
                pos = lap.get_pos_data(pad=1, pad_side='both')
                if car.empty or pos.empty:
                    raise ValueError('Empty raw car or position data; not fabricated')
                t = pos.merge_channels(car, frequency=None).slice_by_lap(lap, interpolate_edges=True)
                if len(t)<2 or t[['Speed','Distance','RPM']].isna().any().any():
                    raise ValueError('Insufficient or missing telemetry')
                result = s.results[s.results.Abbreviation == err['driver']].iloc[0]
                fields = dict(Driver=err['driver'], Team=result.get('TeamName',lap.get('Team')), LapNumber=lap.LapNumber,
                              LapTime_Sec=lap.LapTime.total_seconds() if pd.notna(lap.LapTime) else None,
                              GridPosition=result.get('GridPosition'), FinalPosition=result.get('Position'),
                              Status=result.get('Status'), Year=info['year'], GrandPrix=info['event'], Session=info['session'],
                              AirTemp=s.weather_data.AirTemp.mean(), TrackTemp=s.weather_data.TrackTemp.mean(),
                              Rainfall=bool(s.weather_data.Rainfall.any()))
                for name in ['Compound','TyreLife','Stint','TrackStatus','IsAccurate','Deleted','FreshTyre','PitInTime','PitOutTime','LapStartTime']:
                    fields[name] = lap.get(name)
                for name, value in fields.items():
                    t[name] = value
                # These optional inferred channels caused get_telemetry failures. Do not invent them.
                t['DriverAhead'] = None
                t['DistanceToDriverAhead'] = None
                t = t.reindex(columns=info['columns'])
                path = OUT/f"{stem}_{err['driver']}_lap_{int(float(err['lap']))}.csv"
                tmp = path.with_suffix('.tmp')
                t.to_csv(tmp, index=False)
                tmp.replace(path)
                record.update(status='recovered', rows=len(t), file=str(path.relative_to(DATA)), accurate=bool(lap.IsAccurate),
                              method='Same FastF1 car/position merge and edge interpolation, WITHOUT optional driver-ahead calculation',
                              unavailable_columns=['DriverAhead','DistanceToDriverAhead'])
            except Exception as exc:
                record.update(status='unresolved', error=str(exc), traceback=traceback.format_exc())
            report.append(record)
            print(json.dumps({k:v for k,v in record.items() if k!='traceback'},ensure_ascii=False),flush=True)
            (OUT/'recovery_manifest.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__ == '__main__':
    main()
