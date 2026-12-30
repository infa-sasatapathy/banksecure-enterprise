# FDE showcase script (15–20 minutes)

1. Problem: US retail card-not-present fraud operations — analysts need reliable review recommendations, duplicate suppression, and traceable maker/checker disposition. This is an independent synthetic example, not the actual U.S. Bank architecture.
2. Explain Amplify frontend separation from private EKS, identity and TLS; why CPU online and optional GPU bulk rescoring. Show IaC/GitOps and release artifact SHA.
3. Sign in as ingest, submit normal and suspicious transactions, retry suspicious same ID (same decision), then alter same ID payload (409). Show 401/403 denial via API. Avoid screenshotting tokens.
4. Analyst claims case, recommends fraud, supervisor confirms, auditor reads all events. Demonstrate stale version and unauthorized approval blocked. Show persistent data after UI refresh.
5. Run synthetic replay and show actual local evidence; if AWS deployed, run a new controlled load test, distinguish network latency. Simulate storage failure only in local test, show 503 instead of unsafe approval.
6. Run CPU and GPU benchmark / batch Job if deployed. Compare p95 and throughput at batch sizes, inspect S3 output digest. GPU may lose on small batches. Do not claim acceleration absent measured results.
7. Show model evaluation, low recall at high threshold, review workload, independent validation plan; discuss security/DR gaps and acceptance criteria. Show approved manifest rollback only in sandbox.

Suggested resume line AFTER implementing and validating cloud deployment: Designed and deployed an independent banking fraud-operations reference platform using AWS Amplify, Cognito, API Gateway, EKS, DynamoDB and PyTorch, implementing idempotent scoring, role-based maker/checker case review, auditable decisions and GPU batch benchmarking with Terraform, GitHub Actions and Argo CD. Replace generic claims with measured outcomes; do not represent as employer project or actual customer data.

Article title: Building a Production-Oriented Card Fraud Operations Platform: AWS Amplify, Private EKS, Human-in-the-Loop ML and GPU Batch Rescoring.
