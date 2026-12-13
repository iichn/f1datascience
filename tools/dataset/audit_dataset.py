"""Read-only full CSV audit. Counts exact duplicate driver/lap/session-time keys per session."""
import collections
import json
import time
from pathlib import Path
import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parents[2]
DATA = BASE/'dataset'
OUT = BASE/'verification'/'audit'


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    manifest=json.loads((DATA/'manifest.json').read_text(encoding='utf-8'))
    recovery_path=DATA/'recovered_telemetry'/'recovery_manifest.json'
    recoveries=json.loads(recovery_path.read_text(encoding='utf-8')) if recovery_path.exists() else []
    all_results=[]
    all_laps=[]
    started=time.perf_counter()
    cols=['Driver','LapNumber','SessionTime','Speed','RPM','Throttle','Brake','nGear','Distance','LapTime_Sec','Year','Session','GrandPrix','TrackStatus','IsAccurate','Deleted']
    numeric=['LapNumber','Speed','RPM','Throttle','nGear','Distance','LapTime_Sec']
    for stem,info in manifest['sessions'].items():
        rec=[r for r in recoveries if r['session']==stem and r['status']=='recovered']
        paths=[DATA/info['file']]+[DATA/r['file'] for r in rec]
        count=0; original_count=0; nulls=collections.Counter(); bad=collections.Counter(); ranges={}; keys=[]
        race_green=0; cluster_rows=0; early_drivers=set()
        for fi,path in enumerate(paths):
            for chunk in pd.read_csv(path,usecols=cols,chunksize=100000,low_memory=False):
                count+=len(chunk)
                if fi==0: original_count+=len(chunk)
                keys.append(chunk[['Driver','LapNumber','SessionTime']])
                nulls.update({c:int(v) for c,v in chunk.isna().sum().items()})
                for c in numeric:
                    values=pd.to_numeric(chunk[c],errors='coerce')
                    bad[c+'_non_numeric']+=int((values.isna() & chunk[c].notna()).sum())
                    if values.notna().any():
                        lo,hi=ranges.get(c,(float('inf'),float('-inf')))
                        ranges[c]=(min(lo,float(values.min())),max(hi,float(values.max())))
                for c,lo,hi in [('Speed',0,450),('RPM',0,20000),('Throttle',0,100),('nGear',0,8)]:
                    x=pd.to_numeric(chunk[c],errors='coerce');bad[c+'_outside_plausibility_bounds']+=int(((x<lo)|(x>hi)).sum())
                bad['wrong_year']+=int((chunk.Year!=info['year']).sum())
                bad['wrong_session']+=int((chunk.Session!=info['session']).sum())
                bad['wrong_event']+=int((chunk.GrandPrix!=info['event']).sum())
                race_green+=int(((pd.to_numeric(chunk.TrackStatus,errors='coerce')==1)&(chunk.Speed>0)).sum())
                cluster_rows+=int(((chunk.LapTime_Sec>60)&(chunk.LapTime_Sec<150)).sum())
                early_drivers.update(chunk.loc[chunk.LapNumber<=15,'Driver'].dropna())
        keyframe=pd.concat(keys,ignore_index=True)
        duplicates=int(keyframe.duplicated().sum())
        lapkeys=keyframe[['Driver','LapNumber']].drop_duplicates()
        for row in lapkeys.itertuples(index=False): all_laps.append(dict(stem=stem,Driver=row.Driver,LapNumber=row.LapNumber))
        metadata=pd.read_csv(DATA/'session_metadata'/stem/'laps.csv')
        correct=metadata[(metadata.IsAccurate==True)&(metadata.Deleted!=True)&metadata.LapTime.notna()].copy()
        best=correct.assign(seconds=pd.to_timedelta(correct.LapTime).dt.total_seconds()).sort_values(['seconds','LapNumber']).drop_duplicates('Driver')
        if len(best): best=best[best.seconds<=best.seconds.min()*1.07]
        missing_best=[dict(driver=r.Driver,lap=float(r.LapNumber)) for r in best.itertuples() if not ((lapkeys.Driver==r.Driver)&(lapkeys.LapNumber==r.LapNumber)).any()]
        result=dict(stem=stem,year=info['year'],round=info['round'],session=info['session'],rows=count,original_rows=original_count,
                    manifest_rows_match=original_count==info['rows'],recovered_laps=len(rec),drivers=int(lapkeys.Driver.nunique()),
                    exported_laps=len(lapkeys),metadata_laps=len(metadata),duplicate_sample_keys=duplicates,nulls=dict(nulls),
                    checks=dict(bad),ranges=ranges,green_positive_speed_rows=race_green,task4_original_filter_rows=cluster_rows,
                    early_race_drivers=len(early_drivers) if info['session']=='R' else 0,
                    correct_best_quali_drivers=len(best) if info['session']=='Q' else 0,
                    missing_correct_best_quali_laps=missing_best if info['session']=='Q' else [])
        all_results.append(result)
        (OUT/'sessions.json').write_text(json.dumps(all_results,ensure_ascii=False,indent=2),encoding='utf-8')
        print(f"{len(all_results)}/88 {stem}: {count:,} rows, {duplicates} duplicate keys, {len(lapkeys)}/{len(metadata)} laps",flush=True)
    pd.DataFrame(all_laps).to_csv(OUT/'exported_laps.csv',index=False)
    flat=[{k:v for k,v in r.items() if not isinstance(v,(dict,list))} for r in all_results]
    pd.DataFrame(flat).to_csv(OUT/'sessions.csv',index=False)
    summary=dict(sessions=len(all_results),rows=sum(r['rows'] for r in all_results),original_rows=sum(r['original_rows'] for r in all_results),
                 recovered_rows=sum(r['rows']-r['original_rows'] for r in all_results),duplicate_sample_keys=sum(r['duplicate_sample_keys'] for r in all_results),
                 exported_laps=sum(r['exported_laps'] for r in all_results),metadata_laps=sum(r['metadata_laps'] for r in all_results),
                 all_manifest_row_counts_match=all(r['manifest_rows_match'] for r in all_results),
                 missing_correct_best_quali_laps=[dict(session=r['stem'],**b) for r in all_results for b in r['missing_correct_best_quali_laps']],
                 seconds=round(time.perf_counter()-started,2),
                 limitations=['Plausibility bounds are screening rules, not proof of sensor correctness.',
                              'Duplicate key is Driver+LapNumber+SessionTime inside one session, not a full-row equality check.',
                              'DriverAhead unavailable on recovered laps; original files unchanged.',
                              'Session coverage does not prove source completeness. Metadata laps are source-reported laps.'])
    (OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False),flush=True)


if __name__=='__main__':main()
