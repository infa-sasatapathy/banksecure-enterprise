# Production acceptance gates and limitations

This reference project contains production-oriented controls, not a production-ready bank deployment. Use only a personal sandbox and synthetic data. Targets below are proposed demonstration acceptance criteria, not measured AWS SLAs or actual U.S. Bank policy.

| Gate | Implemented/evidence | Required before real production |
|---|---|---|
| Identity | Local RBAC + JWT unit test, Cognito MFA/groups configured | Enterprise SSO, M2M identity, least privilege and tenant/portfolio scopes, periodic recertification and token revocation policy |
| Integrity | Conditional transaction writes and version CAS tested SQLite; Dynamo implementation present | Real Dynamo integration, concurrent failures, retries/backoff, capacity tests, hot-key redesign |
| Transport | Gateway→ALB TLS config | Verify ACM and TLS; ALB→pods currently HTTP; require approved end-to-end encryption/network segmentation, egress allowlists, network policies and private endpoints |
| Data | No PAN/PII in synthetic schema; PITR and deletion protection configured | Data classification, customer-managed keys and separation, DLP, retention/legal hold; access review |
| Audit | Application-level append-only case events | Separate immutable audit archive (Object Lock/WORM with appropriate retention), CloudTrail, SIEM and tamper-evidence; privileged writers can modify current table |
| Availability | CPU 3 replicas/HPA/PDB, HA NAT template | Multi-AZ failover, AZ disruption, node autoscaler, real metrics-server, rolling upgrades, capacity and incident rehearsals |
| Delivery | OIDC ECR, immutable tags, manual GitOps | Lock transitive dependencies, pin action SHAs and base digests, SBOM/signatures, verified vulnerability scans and admission policy, separate dev/stage/prod accounts and approval |
| Model | Local synthetic tests/metrics and artifact SHA | Real labeled data, independent validation, calibration, fairness, drift, model registry, documented approval and manual fallback |
| Edge | Gateway throttling and frontend headers | WAF/edge architecture (HTTP API lacks direct REST-API-style WAF association), tailored CSP, abuse tests, penetration testing |
| Frontend | React source and CI build workflow | npm install/build/browser e2e not verified here; generate and commit lockfile, audit dependency tree, validate sign-in/MFA and every role |
| DR | Dynamo PITR configured, S3 versioning | Restore into isolated environment, reconcile audit and decisions, cross-region design, measure RTO/RPO |
| GPU | CUDA image and separate Job manifests | GPU quota/device plugin/runtime verification, CPU/GPU benchmark and cost justification |

Proposed sandbox acceptance targets: p95 online API <250 ms at 50 RPS for 15 min; zero lost/duplicated committed decisions; 99.9% availability target subject to dependency and load analysis; RPO <=5 min/RTO <=60 min subject to restore rehearsal; zero unauthorized role transitions. Local 300-request run is not equivalent to sustained AWS load. No actual bank SLO or regulatory compliance claimed.

## Operational runbook
- 503 storage: stop new decisions upstream, retain event IDs, investigate Dynamo throttling/IAM/Pod Identity, retry same IDs with jitter; never default to approve. Check metrics and logs, avoid displaying tokens or transaction payloads.
- Model unavailable: readiness/liveness and GPU availability checks; revert approved CPU image/manifest. Do not send automatic negative decisions. Reconcile unresolved records.
- Stale version 409: refresh case; inspect audit before retry. Do not bypass maker/checker controls.
- Token 401/403: verify expiry, issuer, client, role and MFA; never relax auth to troubleshoot.
- Release rollback: revert Git manifest commit and sync Argo CD; verify model hash and smoke workflow. Amplify redeploy previous approved build. Schema changes require forward/back compatibility plan.
- DR rehearsal: restore DynamoDB PITR to alternate table in sandbox, compare transaction/case/audit counts and sampled histories, review IAM before cutover. Restoration to another table requires deployment config/IAM changes; record actual RTO/RPO.
- Suspected compromise: isolate credentials/workloads, preserve evidence, notify security team per policy, rotate/revoke access, independently verify audit.
