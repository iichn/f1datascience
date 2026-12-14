"""Convert audited original CSVs plus recovery overlays to typed Parquet without cleaning values."""
import argparse
import hashlib
import json
from pathlib import Path
import time
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pyarrow.csv as csv

NUMERIC=['Year','LapNumber','LapTime_Sec','GridPosition','FinalPosition','TyreLife','Stint','Speed','RPM','Throttle','nGear','DRS','Distance','RelativeDistance','X','Y','Z','AirTemp','TrackTemp','DistanceToDriverAhead']
BOOLEAN=['Brake','Rainfall','IsAccurate','Deleted','FreshTyre']


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    manifest=json.loads((args.dataset/'manifest.json').read_text(encoding='utf-8'))
    recovery_file=args.dataset/'recovered_telemetry/recovery_manifest.json'
    recovered=json.loads(recovery_file.read_text(encoding='utf-8')) if recovery_file.exists() else []
    records=[];start=time.perf_counter()
    for stem,entry in manifest['sessions'].items():
        if entry['status']!='complete':raise ValueError(f'Incomplete source: {stem}')
        inputs=[args.dataset/entry['file']]+[args.dataset/r['file'] for r in recovered if r['session']==stem and r['status']=='recovered']
        original=inputs[0]
        if original.stat().st_size!=entry['bytes']:raise ValueError(f'File size changed: {original}')
        columns=entry['columns']
        schema=pa.schema([(c,pa.float64() if c in NUMERIC else pa.bool_() if c in BOOLEAN else pa.string()) for c in columns])
        output=args.output/(stem+'.parquet');tmp=output.with_suffix('.parquet.tmp')
        count=0;original_count=0
        with pq.ParquetWriter(tmp,schema,compression='snappy') as writer:
            for i,path in enumerate(inputs):
                options=csv.ConvertOptions(column_types={f.name:f.type for f in schema},
                    null_values=['','nan','NaN','NA','None'],strings_can_be_null=True,
                    true_values=['True','true','1'],false_values=['False','false','0'])
                with csv.open_csv(path,read_options=csv.ReadOptions(block_size=8*1024*1024),convert_options=options) as reader:
                    for batch in reader:
                        writer.write_table(pa.Table.from_batches([batch],schema=schema))
                        count+=batch.num_rows
                        if i==0:original_count+=batch.num_rows
        if original_count!=entry['rows']:raise ValueError(f'Row mismatch: {stem}')
        if pq.ParquetFile(tmp).metadata.num_rows!=count:raise ValueError('Parquet row mismatch')
        tmp.replace(output)
        records.append(dict(session=stem,rows=count,original_rows=original_count,overlays=len(inputs)-1,bytes=output.stat().st_size))
        print(f'{len(records)}/88 {stem}: {count:,} rows',flush=True)
    result=dict(mode='unfiltered baseline replay',rows=sum(x['rows'] for x in records),sessions=records,
                source_manifest_sha256=hashlib.sha256((args.dataset/'manifest.json').read_bytes()).hexdigest(),
                seconds=time.perf_counter()-start,notes=['No clipping, imputation, filtering or deduplication.','Recovery overlays have missing driver-ahead channels.','Full-session weather is preserved for baseline only; it leaks future information in early-race prediction.'])
    (args.output/'_replay_manifest.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print('PREPARATION COMPLETE',result['rows'],flush=True)


if __name__=='__main__':main()
