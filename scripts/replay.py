"""Synthetic traffic generator; stable IDs permit safe retries, no financial data."""
import argparse,os,random,time,concurrent.futures,statistics,json
import httpx
p=argparse.ArgumentParser();p.add_argument('--url',default='http://127.0.0.1:8000');p.add_argument('--count',type=int,default=100);p.add_argument('--workers',type=int,default=4);p.add_argument('--run-id',required=True);a=p.parse_args()
if not 1<=a.workers<=32 or not 1<=a.count<=10000:raise SystemExit('Bound workers 1..32, count 1..10000')
token=os.environ['INGEST_TOKEN']; rng=random.Random(42); rows=[]
for i in range(a.count):
    high=rng.random()<.15
    rows.append(dict(transaction_id=f'{a.run_id}-{i:06}',amount=8000 if high else round(rng.uniform(1,150),2),transactions_1h=20 if high else 1,distance_km=3000 if high else 2,new_device=int(high),international=int(high)))
with httpx.Client(timeout=10,headers={'Authorization':'Bearer '+token}) as c:
    def send(row):
        start=time.perf_counter()
        try:
            r=c.post(a.url.rstrip('/')+'/v1/transactions',json=row);return r.status_code,(time.perf_counter()-start)*1000
        except httpx.RequestError:return 0,(time.perf_counter()-start)*1000
    start=time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as pool:results=list(pool.map(send,rows))
    duration=time.perf_counter()-start
lat=sorted(x[1] for x in results); ok=sum(x[0]==200 for x in results)
print(json.dumps(dict(requests=len(rows),successful=ok,errors=len(rows)-ok,rps=len(rows)/duration,p50_ms=statistics.median(lat),p95_ms=lat[min(len(lat)-1,int(.95*len(lat)))],status_counts={str(k):sum(x[0]==k for x in results) for k in set(x[0] for x in results)}),indent=2))
raise SystemExit(int(ok!=len(rows)))
