import os, hmac
from dataclasses import dataclass
import jwt
from fastapi import HTTPException, Request
from fastapi.security import HTTPBearer
from fastapi import Depends

bearer=HTTPBearer(auto_error=False)
ROLES={'ingest','analyst','supervisor','auditor'}
@dataclass(frozen=True)
class Actor:
    sub:str
    roles:frozenset

class Auth:
    def __init__(self):
        self.mode=os.getenv('AUTH_MODE','cognito')
        if self.mode=='local':
            if os.getenv('APP_ENV')!='local': raise RuntimeError('Local authentication requires APP_ENV=local')
            self.tokens={r:os.environ['LOCAL_'+r.upper()+'_TOKEN'] for r in ROLES}
            if len(set(self.tokens.values()))!=4 or any(len(t)<16 for t in self.tokens.values()): raise RuntimeError('Use unique local tokens of at least 16 characters')
        elif self.mode=='cognito':
            self.issuer=os.environ['COGNITO_ISSUER'].rstrip('/'); self.client=os.environ['COGNITO_CLIENT_ID']; self.jwks=jwt.PyJWKClient(self.issuer+'/.well-known/jwks.json',timeout=5)
        else: raise RuntimeError('Invalid auth mode')
    def verify(self,token):
        if self.mode=='local':
            for r,t in self.tokens.items():
                if hmac.compare_digest(t,token): return Actor('local-'+r,frozenset([r]))
            raise HTTPException(401,'Invalid credentials')
        try:
            key=self.jwks.get_signing_key_from_jwt(token).key
            claims=jwt.decode(token,key,algorithms=['RS256'],issuer=self.issuer,options={'verify_aud':False,'require':['exp','iat','sub','iss','token_use','client_id']})
            if claims['token_use']!='access' or claims['client_id']!=self.client: raise ValueError()
            if not isinstance(claims.get('cognito:groups',[]),list): raise ValueError()
            return Actor(claims['sub'],frozenset(claims.get('cognito:groups',[])) & ROLES)
        except (jwt.PyJWTError,ValueError,TypeError): raise HTTPException(401,'Invalid credentials')

def require(*roles):
    def dependency(request:Request, credentials=Depends(bearer)):
        if not credentials: raise HTTPException(401,'Bearer token required')
        actor=request.app.state.auth.verify(credentials.credentials)
        if not actor.roles.intersection(roles): raise HTTPException(403,'Insufficient role')
        return actor
    return dependency
