"""Bounded CSV -> Kafka -> MongoDB demo with acknowledged sends and idempotent writes.

Dedicated topic, database and collection. No collection drops or offset auto-commit.
Replays the topic from earliest on each run to test duplicate-safe recovery.
"""
import argparse
import hashlib
import json
from pathlib import Path
import time
from kafka import KafkaProducer,KafkaConsumer,TopicPartition
from kafka.admin import KafkaAdminClient,NewTopic
from kafka.errors import TopicAlreadyExistsError
from pymongo import MongoClient,UpdateOne
from pymongo.write_concern import WriteConcern
import pandas as pd


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--csv',type=Path,nargs='+',required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--rows-per-file',type=int,default=10000)
    p.add_argument('--kafka',default='127.0.0.1:19092')
    p.add_argument('--mongo',default='mongodb://127.0.0.1:27018/')
    p.add_argument('--topic',default='f1-demo-telemetry')
    p.add_argument('--database',default='f1_demo')
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    started=time.perf_counter();report={'status':'running','topic':a.topic,'database':a.database,'source_files':[str(f) for f in a.csv]}
    target=a.output/'ingestion.json';target.write_text(json.dumps(report,indent=2),encoding='utf-8')
    expected={}
    for path in a.csv:
        df=pd.read_csv(path,nrows=a.rows_per_file)
        for doc in json.loads(df.to_json(orient='records',double_precision=15)):
            # Original fields, including Date and SessionTime, are part of the content identity.
            doc['_id']=hashlib.sha256(json.dumps(doc,sort_keys=True,allow_nan=False,separators=(',',':')).encode()).hexdigest()
            expected[doc['_id']]=doc
    admin=KafkaAdminClient(bootstrap_servers=a.kafka,request_timeout_ms=20000)
    try:admin.create_topics([NewTopic(a.topic,num_partitions=3,replication_factor=1)])
    except TopicAlreadyExistsError:pass
    admin.close()
    client=MongoClient(a.mongo,serverSelectionTimeoutMS=15000);client.admin.command('ping')
    collection=client[a.database]['telemetry'].with_options(write_concern=WriteConcern(w=1,j=True))
    before=collection.count_documents({})
    producer=KafkaProducer(bootstrap_servers=a.kafka,acks='all',retries=3,max_block_ms=20000,
        value_serializer=lambda v:json.dumps(v,allow_nan=False).encode())
    values=list(expected.values());batches=0
    for i in range(0,len(values),250):
        producer.send(a.topic,value=values[i:i+250]).get(timeout=30);batches+=1
    producer.flush();producer.close()
    consumer=KafkaConsumer(bootstrap_servers=a.kafka,enable_auto_commit=False,group_id='f1-demo-idempotence-check',
        value_deserializer=lambda v:json.loads(v.decode()),request_timeout_ms=30000)
    partitions=consumer.partitions_for_topic(a.topic)
    assigned=[TopicPartition(a.topic,n) for n in sorted(partitions)]
    consumer.assign(assigned);consumer.seek_to_beginning(*assigned)
    ends=consumer.end_offsets(assigned);received=0;deadline=time.monotonic()+180
    try:
        while any(consumer.position(tp)<ends[tp] for tp in assigned):
            if time.monotonic()>deadline:raise TimeoutError('Consumer did not reach captured Kafka offsets')
            for messages in consumer.poll(timeout_ms=1000,max_records=20).values():
                docs=[d for m in messages for d in m.value]
                if docs:
                    collection.bulk_write([UpdateOne({'_id':d['_id']},{'$setOnInsert':d},upsert=True) for d in docs],ordered=False)
                    received+=len(docs)
            # Acknowledge only after durable MongoDB writes. A crash before this causes safe replay.
            consumer.commit()
    finally:consumer.close()
    collection.create_index([('Year',1),('Session',1),('GrandPrix',1)])
    present={d['_id']:d for d in collection.find({'_id':{'$in':list(expected)}})}
    assert set(present)==set(expected),'Missing MongoDB rows'
    assert all(present[k]==expected[k] for k in expected),'MongoDB payload mismatch'
    frame=pd.DataFrame(values)
    reference=frame.groupby(['Year','Session','GrandPrix','Driver'],dropna=False).Speed.agg(['count','mean']).reset_index()
    reference.to_csv(a.output/'reference_aggregation.csv',index=False)
    (a.output/'expected_ids.json').write_text(json.dumps(list(expected)),encoding='utf-8')
    report.update(status='complete',expected_unique_rows=len(expected),mongo_before=before,mongo_after=collection.count_documents({}),
        producer_batches=batches,replayed_rows=received,exact_payload_match=True,seconds=time.perf_counter()-started,
        note='One broker, three partitions, local standalone MongoDB. Not a scaling/failover benchmark.')
    target.write_text(json.dumps(report,indent=2),encoding='utf-8');client.close();print(json.dumps(report,indent=2))


if __name__=='__main__':main()
