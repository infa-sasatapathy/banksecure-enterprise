# Architecture and engineering decisions

```mermaid
flowchart TB
  Source[Simulated payment event source] --> API[API Gateway HTTP API / JWT]
  UI[Amplify React operations console] --> API
  UI --> ID[Cognito user pool / MFA]
  API --> Link[VPC Link]
  Link --> ALB[Internal ALB / HTTPS]
  ALB --> EKS[Private EKS CPU service / FastAPI]
  EKS --> M[PyTorch model / immutable checkpoint]
  EKS --> D[DynamoDB decisions cases audit]
  S3[S3 synthetic input] --> GPU[EKS GPU batch Job]
  GPU --> Out[S3 advisory scores + provenance]
  EKS --> P[Prometheus / alerts]
  Git[GitHub Actions / ECR] --> EKS
  Git --> UI
  Repo[Reviewed manifests / Argo CD] --> EKS
```

Browser calls API Gateway directly, not through Amplify. Gateway verifies Cognito token and scope; API independently checks signature, issuer, lifetime, client_id, token_use and Cognito group. Four roles: ingest (write simulated event), analyst (read/claim/recommend own case), supervisor (read and confirm/return someone else's recommendation), auditor (read only). No role derives from client-supplied headers. Production user pool is admin-created, MFA enabled, no self sign-up. Ingestion identity uses a demo human account, not bank machine credentials; workload identity design is a production gate.

## Decision write transaction
`POST /v1/transactions`: validate bounded 5-feature payload and synthetic ID, hash canonical request, look up ledger, score if new, atomically create decision plus case/audit if review needed. Identical retries return existing model result; changed payload with same ID returns 409. Storage failure returns 503, caller must retain event and route to manual policy rather than interpret as low risk. No external action is initiated. Concurrency uses unique keys and conditional writes. Raw features are not persisted in ledger; reasons are deterministic signals, not feature attributions. Model probability is not calibrated real-world fraud probability. Model hash and policy version on every decision. Case state and audit are committed atomically with version CAS.

Case states: OPEN → IN_REVIEW → PENDING_APPROVAL → CLOSED_FRAUD/CLOSED_CLEAR. Supervisor can return to IN_REVIEW. A user cannot approve a case they own, even if granted both groups. `expected_version` prevents lost updates. Audit rows are append-only at application level, not immutable against privileged administrators. All roles operate one synthetic tenant. List endpoints paginate by ID; metrics in UI describe loaded records only. DynamoDB partition keys TXN and CASE are deliberately simple and can become hot; partition sharding/index design and query access review are necessary at bank scale. No real PII is supported.

## Online vs batch
Low-latency small tabular model may run faster on CPU. GPU Job scores a bounded synthetic JSONL shard, writes new S3 object with If-None-Match and records model/input SHA-256. Job is separately authorized; it cannot write online decision ledger. Benchmark CPU and GPU over 1/32/512/4096 rows with warmups. Bulk historical rescoring is a separate advisory workflow, not automatic reopening or duplicate authorization. Large datasets require partitioned batch orchestration. Current batch model is deliberately simple; GPU economic value is unproven.
