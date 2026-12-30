import time,jwt,pytest
from types import SimpleNamespace
from cryptography.hazmat.primitives.asymmetric import rsa
from auth import Auth
from fastapi import HTTPException

def test_cognito_token_validation(monkeypatch):
    monkeypatch.setenv('AUTH_MODE','cognito');monkeypatch.setenv('COGNITO_ISSUER','https://issuer.example');monkeypatch.setenv('COGNITO_CLIENT_ID','client');auth=Auth();key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    monkeypatch.setattr(auth.jwks,'get_signing_key_from_jwt',lambda t:SimpleNamespace(key=key.public_key()))
    c={'iss':auth.issuer,'sub':'user','client_id':'client','iat':int(time.time()),'exp':int(time.time())+300,'token_use':'access','cognito:groups':['analyst','unknown']}
    def token(claims):return jwt.encode(claims,key,algorithm='RS256')
    assert auth.verify(token(c)).roles=={'analyst'}
    for bad in [{'client_id':'wrong'},{'token_use':'id'},{'exp':int(time.time())-1},{'iss':'https://wrong.example'}]:
        with pytest.raises(HTTPException) as e:auth.verify(token({**c,**bad}))
        assert e.value.status_code==401
