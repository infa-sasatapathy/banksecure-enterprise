import json,pytest
from batch_score import score_bytes
from test_api import payload

def test_batch():
    raw=b'\n'.join(json.dumps(p).encode() for p in [payload('batch-0001'),payload('batch-0002',False)])
    r=score_bytes(raw);assert r['count']==2 and r['results'][0]['risk']=='high' and r['results'][1]['risk']=='low';assert len(r['input_sha256'])==64

def test_duplicate_batch():
    row=json.dumps(payload()).encode()
    with pytest.raises(ValueError,match='Duplicate'):score_bytes(row+b'\n'+row)
