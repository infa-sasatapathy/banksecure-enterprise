"""Atomic conditional writes, identical domain semantics for SQLite and DynamoDB."""
import json, sqlite3, os
from decimal import Decimal
from boto3.dynamodb.types import TypeSerializer, TypeDeserializer

class Conflict(Exception): pass

def pack(x):
    return json.dumps(x, sort_keys=True, separators=(',', ':'), allow_nan=False)

class SQLiteStore:
    def __init__(self,path):
        self.path=path
        with self.conn() as c:
            c.execute('PRAGMA journal_mode=WAL')
            c.execute('CREATE TABLE IF NOT EXISTS records (pk TEXT, sk TEXT, version INTEGER, body TEXT, PRIMARY KEY(pk,sk))')
    def conn(self): return sqlite3.connect(self.path, timeout=10)
    def get(self,pk,sk):
        with self.conn() as c:
            row=c.execute('SELECT body FROM records WHERE pk=? AND sk=?',(pk,sk)).fetchone()
            return json.loads(row[0]) if row else None
    def page(self,pk,after='',limit=50):
        with self.conn() as c:
            rows=c.execute('SELECT body FROM records WHERE pk=? AND sk>? ORDER BY sk LIMIT ?', (pk,after,limit+1)).fetchall()
        items=[json.loads(r[0]) for r in rows[:limit]]
        return {'items':items,'next_cursor':items[-1]['sk'] if len(rows)>limit else None}
    def write(self,changes):
        with self.conn() as c:
            c.execute('BEGIN IMMEDIATE')
            try:
                for item,expected in changes:
                    if expected is None:
                        c.execute('INSERT INTO records VALUES (?,?,?,?)',(item['pk'],item['sk'],item['version'],pack(item)))
                    elif c.execute('UPDATE records SET version=?,body=? WHERE pk=? AND sk=? AND version=?',(item['version'],pack(item),item['pk'],item['sk'],expected)).rowcount!=1:
                        raise Conflict()
            except sqlite3.IntegrityError as e: raise Conflict() from e

class DynamoStore:
    def __init__(self,table):
        import boto3
        self.table=table; self.client=boto3.client('dynamodb'); self.s=TypeSerializer(); self.d=TypeDeserializer()
    def encode(self,x): return {k:self.s.serialize(v) for k,v in x.items()}
    def decode(self,x): return json.loads(x['body']['S'])
    def get(self,pk,sk):
        r=self.client.get_item(TableName=self.table,Key=self.encode({'pk':pk,'sk':sk}),ConsistentRead=True)
        return self.decode(r['Item']) if 'Item' in r else None
    def page(self,pk,after='',limit=50):
        r=self.client.query(TableName=self.table,KeyConditionExpression='pk = :p AND sk > :s',ExpressionAttributeValues=self.encode({':p':pk,':s':after or ' '}),ConsistentRead=True,Limit=limit)
        items=[self.decode(x) for x in r['Items']]
        return {'items':items,'next_cursor':items[-1]['sk'] if items and r.get('LastEvaluatedKey') else None}
    def write(self,changes):
        ops=[]
        for item,expected in changes:
            p={'TableName':self.table,'Item':self.encode({'pk':item['pk'],'sk':item['sk'],'version':item['version'],'body':pack(item)})}
            if expected is None: p['ConditionExpression']='attribute_not_exists(pk)'
            else:
                p.update(ConditionExpression='#v = :v',ExpressionAttributeNames={'#v':'version'},ExpressionAttributeValues=self.encode({':v':expected}))
            ops.append({'Put':p})
        try: self.client.transact_write_items(TransactItems=ops)
        except self.client.exceptions.TransactionCanceledException as e:
            reasons=e.response.get('CancellationReasons',[])
            if any(r.get('Code')=='ConditionalCheckFailed' for r in reasons): raise Conflict() from e
            raise
