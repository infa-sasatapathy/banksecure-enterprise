import json
import numpy as np
import torch
from sklearn.metrics import average_precision_score, roc_auc_score, precision_score, recall_score
from model import network, transform, PATH, VERSION, predict

def dataset(n, seed):
    rng = np.random.default_rng(seed)
    x = np.column_stack([rng.lognormal(4.5, 1.5, n), rng.poisson(2, n), rng.exponential(100, n), rng.binomial(1,.12,n), rng.binomial(1,.08,n)])
    z = -5.5 + 0.65*np.log1p(x[:,0]) + .28*x[:,1] + .002*x[:,2] + 1.5*x[:,3] + 1.1*x[:,4]
    y = rng.binomial(1, 1/(1+np.exp(-z)))
    return x, y

if __name__ == '__main__':
    torch.manual_seed(42); torch.set_num_threads(2)
    x,y=dataset(16000,42); xt=transform(x); yt=torch.tensor(y,dtype=torch.float32)
    m=network(); opt=torch.optim.Adam(m.parameters(),lr=.003); loss= torch.nn.BCEWithLogitsLoss()
    for _ in range(20):
        for ids in torch.randperm(len(y)).split(256):
            opt.zero_grad(); l=loss(m(xt[ids]).flatten(),yt[ids]); l.backward(); opt.step()
    torch.save(m.state_dict(), PATH)
    x,y=dataset(4000,43); p=np.array(predict(m.eval(),x,'cpu')); labels=p>=.65
    print(json.dumps({'model':VERSION,'test_rows':len(y),'positive_rate':float(y.mean()),'roc_auc':roc_auc_score(y,p),'pr_auc_average_precision':average_precision_score(y,p),'precision_at_0.65':precision_score(y,labels,zero_division=0),'recall_at_0.65':recall_score(y,labels,zero_division=0)},indent=2))
