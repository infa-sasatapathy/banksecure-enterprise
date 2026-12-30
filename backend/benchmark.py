import argparse,time,json,numpy as np,torch
from model import load,predict
from train import dataset
p=argparse.ArgumentParser();p.add_argument('--device',choices=['cpu','cuda'],default='cpu');p.add_argument('--runs',type=int,default=50);a=p.parse_args()
if a.device=='cuda' and not torch.cuda.is_available(): raise SystemExit('CUDA unavailable')
torch.set_num_threads(2); m=load(a.device)
for size in [1,32,512,4096]:
    x,_=dataset(size,44)
    for _ in range(10): predict(m,x,a.device)
    times=[]
    for _ in range(a.runs):
        t=time.perf_counter();predict(m,x,a.device);times.append((time.perf_counter()-t)*1000)
    print(json.dumps({'device':a.device,'batch':size,'p50_ms':float(np.percentile(times,50)),'p95_ms':float(np.percentile(times,95)),'rows_per_second':size*1000/np.mean(times)}))
