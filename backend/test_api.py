import os,pytest
from fastapi.testclient import TestClient
from concurrent.futures import ThreadPoolExecutor
from main import app
from store import SQLiteStore,Conflict

TOKENS={r:'test-'+r+'-not-a-real-secret' for r in ['ingest','analyst','supervisor','auditor']}
def h(r): return {'Authorization':'Bearer '+TOKENS[r]}
def payload(id='test-txn-0001',high=True): return dict(transaction_id=id,amount=8000 if high else 20,transactions_1h=20 if high else 1,distance_km=3000 if high else 2,new_device=int(high),international=int(high))
@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setenv('APP_ENV','local');monkeypatch.setenv('AUTH_MODE','local');monkeypatch.setenv('SQLITE_PATH',str(tmp_path/'test.db'));monkeypatch.delenv('DYNAMODB_TABLE',raising=False)
    for r,t in TOKENS.items():monkeypatch.setenv('LOCAL_'+r.upper()+'_TOKEN',t)
    with TestClient(app) as c:yield c

def post(c,p=None,r='ingest'):return c.post('/v1/transactions',json=p or payload(),headers=h(r))
def act(c,id,action,version,reason,r='analyst'):return c.post(f'/v1/cases/{id}/actions',json=dict(action=action,expected_version=version,reason=reason),headers=h(r))
def test_auth(client):
    assert client.get('/v1/cases').status_code==401
    assert post(client,r='analyst').status_code==403
    assert client.get('/v1/cases',headers=h('ingest')).status_code==403
    assert client.get('/v1/me',headers={'Authorization':'Bearer wrong'}).status_code==401

def test_high_low(client):
    a=post(client).json();b=post(client,payload('test-txn-0002',False)).json()
    assert a['risk']=='high' and a['case_id'];assert b['risk']=='low' and b['case_id'] is None
    assert len(a['model_sha256'])==64

def test_replay_and_conflict(client):
    a=post(client).json(); b=post(client).json();assert b['replayed'] and a['score']==b['score']
    assert post(client,payload(high=False)).status_code==409
    assert len(client.get('/v1/cases',headers=h('auditor')).json()['items'])==1

def test_validation(client):
    assert post(client,{**payload(),'amount':-1}).status_code==422
    assert post(client,{**payload(),'card_number':'not-allowed'}).status_code==422
    assert post(client,{**payload(),'transaction_id':'a'}).status_code==422

def test_workflow(client):
    id=post(client).json()['case_id']
    assert act(client,id,'confirm',1,'review_approved','supervisor').status_code==403
    assert act(client,id,'claim',1,'investigation_started').json()['status']=='IN_REVIEW'
    assert act(client,id,'claim',1,'investigation_started').status_code==409
    assert act(client,id,'recommend_fraud',2,'suspicious_pattern').json()['status']=='PENDING_APPROVAL'
    assert act(client,id,'confirm',3,'review_approved').status_code==403
    assert act(client,id,'confirm',3,'review_approved','supervisor').json()['status']=='CLOSED_FRAUD'
    audit=client.get(f'/v1/cases/{id}/audit',headers=h('auditor')).json()['items']
    assert [a['action'] for a in audit]==['created','claim','recommend_fraud','confirm']

def test_return_and_clear(client):
    id=post(client).json()['case_id'];act(client,id,'claim',1,'investigation_started')
    assert act(client,id,'recommend_clear',2,'review_approved').status_code==422
    act(client,id,'recommend_clear',2,'customer_verified')
    assert act(client,id,'return',3,'additional_review_required','supervisor').json()['status']=='IN_REVIEW'
    act(client,id,'recommend_clear',4,'customer_verified')
    assert act(client,id,'confirm',5,'review_approved','supervisor').json()['status']=='CLOSED_CLEAR'

def test_concurrent_replay(client):
    with ThreadPoolExecutor(max_workers=4) as pool: results=list(pool.map(lambda _:post(client),range(4)))
    assert all(r.status_code==200 for r in results)
    assert sum(not r.json()['replayed'] for r in results)==1

def test_pagination(client):
    for i in range(3):post(client,payload(f'test-txn-000{i}',False))
    first=client.get('/v1/transactions?limit=2',headers=h('auditor')).json(); assert len(first['items'])==2 and first['next_cursor']
    second=client.get('/v1/transactions',params={'cursor':first['next_cursor']},headers=h('auditor')).json(); assert len(second['items'])==1

def test_atomic_rollback(tmp_path):
    s=SQLiteStore(str(tmp_path/'a.db')); a={'pk':'x','sk':'a','version':1};b={'pk':'x','sk':'b','version':1};s.write([(a,None)])
    with pytest.raises(Conflict):s.write([(b,None),(a,None)])
    assert s.get('x','b') is None

def test_storage_failure(client,monkeypatch):
    def broken(*a):raise RuntimeError('private error')
    monkeypatch.setattr(app.state.store,'write',broken)
    response=post(client);assert response.status_code==503 and 'private error' not in response.text
    assert app.state.store.get('TXN','test-txn-0001') is None

def test_metrics(client):
    post(client); assert 'fraud_transactions_total' in client.get('/metrics').text; assert client.get('/ready').status_code==200
