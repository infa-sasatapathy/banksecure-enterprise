import os,time,hashlib,uuid,logging
from contextlib import asynccontextmanager
from datetime import datetime,timezone
from typing import Literal
import torch
from fastapi import FastAPI, HTTPException, Request, Response, Depends, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ConfigDict
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from model import load,predict,FEATURES,VERSION,PATH
from auth import Auth,require
from store import SQLiteStore,DynamoStore,Conflict,pack

DEVICE=os.getenv('MODEL_DEVICE','cpu')
POLICY='cnp-review-v2'; REVIEW=.30; HIGH=.65
COUNT=Counter('fraud_transactions_total','New decisions',['risk']); LAT=Histogram('fraud_inference_seconds','Model execution',['device']); ERR=Counter('fraud_storage_errors_total','Storage failures'); CASE=Counter('fraud_case_actions_total','Case actions',['action'])
LOG=logging.getLogger('banksecure')
class Transaction(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    transaction_id:str=Field(pattern=r'^[A-Za-z0-9_-]{8,80}$')
    amount:float=Field(ge=0,le=1000000)
    transactions_1h:int=Field(ge=0,le=1000)
    distance_km:float=Field(ge=0,le=40000)
    new_device:Literal[0,1]
    international:Literal[0,1]
class Action(BaseModel):
    model_config=ConfigDict(extra='forbid')
    action:Literal['claim','recommend_fraud','recommend_clear','confirm','return']
    expected_version:int=Field(ge=1)
    reason:Literal['investigation_started','suspicious_pattern','customer_verified','evidence_insufficient','review_approved','additional_review_required']

def now(): return datetime.now(timezone.utc).isoformat()
def record(pk,sk,version=1,**fields): return {'pk':pk,'sk':sk,'version':version,**fields}
def event(case,actor,action,reason): return record('AUDIT#'+case['sk'],f"{case['version']:010d}",actor=actor,action=action,reason=reason,status=case['status'],at=now())
@asynccontextmanager
async def lifespan(app):
    app.state.auth=Auth()
    table=os.getenv('DYNAMODB_TABLE')
    if table and app.state.auth.mode=='local': raise RuntimeError('Local auth cannot access DynamoDB')
    if not table and os.getenv('APP_ENV')!='local': raise RuntimeError('Production requires DynamoDB')
    app.state.store=DynamoStore(table) if table else SQLiteStore(os.getenv('SQLITE_PATH','banksecure.db'))
    if DEVICE not in ('cpu','cuda') or (DEVICE=='cuda' and not torch.cuda.is_available()): raise RuntimeError('Inference device unavailable')
    torch.set_num_threads(int(os.getenv('TORCH_THREADS','2')))
    app.state.model=load(DEVICE); app.state.digest=hashlib.sha256(PATH.read_bytes()).hexdigest()
    yield
app=FastAPI(title='BankSecure Risk Operations',version='2.0',lifespan=lifespan,docs_url=None if os.getenv('APP_ENV')!='local' else '/docs',redoc_url=None,openapi_url=None if os.getenv('APP_ENV')!='local' else '/openapi.json')
app.add_middleware(CORSMiddleware,allow_origins=os.getenv('CORS_ORIGINS','http://localhost:5173,http://127.0.0.1:5173').split(','),allow_methods=['GET','POST'],allow_headers=['Authorization','Content-Type'])
@app.exception_handler(RequestValidationError)
async def invalid(request,exc):
    return JSONResponse(status_code=422,content={'detail':'Invalid request schema or value'})
@app.middleware('http')
async def headers(request,call_next):
    rid=str(uuid.uuid4()); start=time.monotonic(); response=await call_next(request); response.headers['Cache-Control']='no-store'; response.headers['X-Request-ID']=rid
    LOG.info('request id=%s method=%s route=%s status=%s latency_ms=%.2f',rid,request.method,getattr(request.scope.get('route'),'path','unmatched'),response.status_code,(time.monotonic()-start)*1000)
    return response
@app.get('/health')
def health(request:Request): return {'status':'ok','device':DEVICE,'model_version':VERSION}
@app.get('/ready')
def ready(request:Request):
    safe(lambda: request.app.state.store.get('SYSTEM','probe')); return {'status':'ready'}
@app.get('/metrics',include_in_schema=False)
def metrics(): return Response(generate_latest(),media_type=CONTENT_TYPE_LATEST)
def safe(fn):
    try: return fn()
    except Conflict: raise
    except Exception:
        ERR.inc(); LOG.error('storage operation failed'); raise HTTPException(503,'Decision store unavailable; retry with the same transaction ID')

def flags(t):
    return [label for condition,label in [(t.amount>=1000,'large_amount'),(t.transactions_1h>=5,'high_velocity'),(t.distance_km>=500,'unusual_distance'),(t.new_device==1,'new_device'),(t.international==1,'cross_border')] if condition]
@app.get('/v1/me')
def me(actor=Depends(require('ingest','analyst','supervisor','auditor'))): return {'sub':actor.sub,'roles':sorted(actor.roles)}
@app.post('/v1/transactions')
def ingest(t:Transaction,request:Request,actor=Depends(require('ingest'))):
    store=request.app.state.store; digest=hashlib.sha256(pack(t.model_dump()).encode()).hexdigest()
    def replay():
        old=safe(lambda:store.get('TXN',t.transaction_id))
        if old and old['input_hash']!=digest: raise HTTPException(409,'Transaction ID already used for a different payload')
        return old
    old=replay()
    if old: return {**old,'replayed':True}
    start=time.perf_counter()
    try: score=float(predict(request.app.state.model,[[getattr(t,f) for f in FEATURES]],DEVICE)[0])
    except Exception: raise HTTPException(503,'Model unavailable; route to manual handling upstream')
    LAT.labels(DEVICE).observe(time.perf_counter()-start)
    risk='high' if score>=HIGH else 'review' if score>=REVIEW else 'low'
    signals=flags(t); txn=record('TXN',t.transaction_id,input_hash=digest,score=round(score,6),risk=risk,signals=signals,model=VERSION,model_sha256=request.app.state.digest,policy=POLICY,device=DEVICE,actor=actor.sub,at=now(),recommendation='manual_review' if risk!='low' else 'no_review_recommended',case_id=t.transaction_id if risk!='low' else None)
    changes=[(txn,None)]
    if risk!='low':
        case=record('CASE',t.transaction_id,status='OPEN',owner=None,recommendation=None,risk=risk,score=txn['score'],signals=signals,created_at=now(),updated_at=now())
        changes.extend([(case,None),(event(case,actor.sub,'created','model_review'),None)])
    try: safe(lambda:store.write(changes))
    except Conflict:
        old=replay()
        if old:return {**old,'replayed':True}
        raise HTTPException(409,'Concurrent update; retry same transaction ID')
    COUNT.labels(risk).inc(); return {**txn,'replayed':False}
@app.get('/v1/transactions')
def transactions(request:Request,cursor:str='',limit:int=Query(50,ge=1,le=100),actor=Depends(require('analyst','supervisor','auditor'))): return safe(lambda:request.app.state.store.page('TXN',cursor,limit))
@app.get('/v1/cases')
def cases(request:Request,cursor:str='',limit:int=Query(50,ge=1,le=100),actor=Depends(require('analyst','supervisor','auditor'))): return safe(lambda:request.app.state.store.page('CASE',cursor,limit))
@app.get('/v1/cases/{case_id}/audit')
def audit(case_id:str,request:Request,cursor:str='',limit:int=Query(50,ge=1,le=100),actor=Depends(require('analyst','supervisor','auditor'))): return safe(lambda:request.app.state.store.page('AUDIT#'+case_id,cursor,limit))
@app.post('/v1/cases/{case_id}/actions')
def action(case_id:str,a:Action,request:Request,actor=Depends(require('analyst','supervisor'))):
    store=request.app.state.store; case=safe(lambda:store.get('CASE',case_id))
    if not case: raise HTTPException(404,'Case not found')
    if case['version']!=a.expected_version: raise HTTPException(409,'Stale case version; refresh')
    status=case['status']; owner=case['owner']; recommendation=case['recommendation']; act=a.action
    allowed={'claim':{'investigation_started'},'recommend_fraud':{'suspicious_pattern'},'recommend_clear':{'customer_verified','evidence_insufficient'},'confirm':{'review_approved'},'return':{'additional_review_required'}}
    if a.reason not in allowed[act]: raise HTTPException(422,'Reason incompatible with action')
    if act=='claim' and status=='OPEN' and 'analyst' in actor.roles: status='IN_REVIEW'; owner=actor.sub
    elif act in ('recommend_fraud','recommend_clear') and status=='IN_REVIEW' and owner==actor.sub and 'analyst' in actor.roles: status='PENDING_APPROVAL'; recommendation='FRAUD' if act=='recommend_fraud' else 'CLEAR'
    elif act in ('confirm','return') and status=='PENDING_APPROVAL' and 'supervisor' in actor.roles and actor.sub!=owner:
        status='CLOSED_'+recommendation if act=='confirm' else 'IN_REVIEW'
        if act=='return': recommendation=None
    else: raise HTTPException(403,'Transition not permitted for this actor or case state')
    updated={**case,'version':case['version']+1,'status':status,'owner':owner,'recommendation':recommendation,'updated_at':now()}
    try: safe(lambda:store.write([(updated,case['version']),(event(updated,actor.sub,act,a.reason),None)]))
    except Conflict: raise HTTPException(409,'Concurrent case update; refresh')
    CASE.labels(act).inc(); return updated
