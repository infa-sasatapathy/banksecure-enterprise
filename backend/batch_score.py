"""Bounded synthetic portfolio rescoring, separate from the online decision ledger."""
import argparse,hashlib,json,os,sys
from pathlib import Path
import torch
from model import load,predict,FEATURES,PATH,VERSION
from main import Transaction,POLICY,REVIEW,HIGH,flags
MAX_BYTES=16*1024*1024

def score_bytes(raw,device='cpu',batch_size=512):
    if len(raw)>MAX_BYTES:raise ValueError('Input exceeds 16 MiB; shard upstream')
    rows=[Transaction.model_validate_json(line) for line in raw.splitlines() if line.strip()]
    if not rows or len(rows)>50000:raise ValueError('Expected 1..50000 rows per shard')
    if len({r.transaction_id for r in rows})!=len(rows):raise ValueError('Duplicate transaction IDs in shard')
    if not 1<=batch_size<=4096:raise ValueError('Invalid batch size')
    if device=='cuda' and not torch.cuda.is_available():raise RuntimeError('CUDA unavailable')
    torch.set_num_threads(2);m=load(device);sha=hashlib.sha256(PATH.read_bytes()).hexdigest();out=[]
    for start in range(0,len(rows),batch_size):
        batch=rows[start:start+batch_size];scores=predict(m,[[getattr(r,f) for f in FEATURES] for r in batch],device)
        for r,s in zip(batch,scores):out.append(dict(transaction_id=r.transaction_id,score=round(s,6),risk='high' if s>=HIGH else 'review' if s>=REVIEW else 'low',signals=flags(r)))
    return dict(schema_version=1,model=VERSION,model_sha256=sha,policy=POLICY,input_sha256=hashlib.sha256(raw).hexdigest(),device=device,count=len(out),results=out)

def main():
    p=argparse.ArgumentParser();p.add_argument('--device',choices=['cpu','cuda'],default='cpu');p.add_argument('--batch-size',type=int,default=512);p.add_argument('--input');p.add_argument('--output');p.add_argument('--bucket');p.add_argument('--input-key');p.add_argument('--output-key');a=p.parse_args()
    if a.bucket:
        if not a.input_key or not a.output_key or not a.input_key.startswith('input/') or not a.output_key.startswith('output/'):p.error('S3 keys require input/ and output/ prefixes')
        import boto3
        s3=boto3.client('s3');obj=s3.get_object(Bucket=a.bucket,Key=a.input_key);raw=obj['Body'].read(MAX_BYTES+1)
        result=score_bytes(raw,a.device,a.batch_size);body=json.dumps(result,separators=(',',':')).encode();s3.put_object(Bucket=a.bucket,Key=a.output_key,Body=body,ContentType='application/json',IfNoneMatch='*');print(json.dumps({k:v for k,v in result.items() if k!='results'}))
    else:
        if not a.input or not a.output:p.error('Specify --input and --output')
        with open(a.input,'rb') as f:raw=f.read(MAX_BYTES+1)
        result=score_bytes(raw,a.device,a.batch_size)
        with open(a.output,'x',encoding='utf-8') as f:json.dump(result,f)
        print(json.dumps({k:v for k,v in result.items() if k!='results'}))
if __name__=='__main__':main()
