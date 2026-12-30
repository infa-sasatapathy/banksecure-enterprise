# BankSecure Risk Intelligence — enterprise banking reference implementation

Independent portfolio project inspired by US retail banking fraud operations, NOT affiliated with, approved by, or deployed at U.S. Bank. Synthetic data only. No payment authorization, fund movement, real account/card details, or automatic adverse action. The application recommends review, and a human analyst and separate supervisor close a case. A deployable reference implementation is not a production-certified banking system. Read `docs/production-gates.md` before deployment.

## What is implemented
- Online card-not-present risk scoring with versioned PyTorch model and policy, persisted decision ledger, idempotent transaction IDs and conditional writes.
- Analyst work queue, claim/recommend/return/confirm workflow, four-eyes approval, optimistic concurrency, audit history and read-only auditor role.
- React dashboard hosted on Amplify, Cognito MFA/groups and backend verification of RS256 access tokens. Local explicit role tokens and SQLite for Windows development; DynamoDB transactional storage in AWS.
- EKS CPU deployment with multi-AZ placement preference, HPA, PDB, private workers, TLS API Gateway to internal ALB, ECR, Pod Identity and reviewed GitOps. ALB to pods is HTTP; see gates.
- GPU batch rescoring and benchmark Jobs, S3 restricted input/output storage, model and input digest, no changes to online decisions. GPU hardware optional; online service remains CPU.
- CI, observability rules, synthetic replay utility, evidence, model card, architecture and deployment/runbooks. No real bank infrastructure is included.

## Start locally on Windows (PowerShell)
Prerequisites: Git, Python 3.12, Node.js 22, npm. No WSL, Docker or AWS required. From extracted repository root:

```powershell
py -3.12 -m venv .venv312
.\.venv312\Scripts\python.exe -m pip install --upgrade pip
.\.venv312\Scripts\python.exe -m pip install torch==2.5.1 --index-url https://download.pytorch.org/whl/cpu
.\.venv312\Scripts\python.exe -m pip install -r backend\requirements.txt
cd backend
$env:APP_ENV='local'
..\.venv312\Scripts\python.exe -m pytest -q
Get-FileHash model.pt -Algorithm SHA256
Get-Content model.sha256
cd ..
```

The included synthetic model is a single release artifact; do not train on every container build. Check SHA-256 above. Local dependencies are reproducible direct pins, not a fully locked or security-approved environment; perform dependency updates/audit before cloud exposure.

Start backend (prints four randomly generated LOCAL role tokens, keep them private; use only loopback). If PowerShell execution policy blocks scripts, inspect file then invoke `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start-local.ps1` for this process only; no machine-wide changes.

```powershell
.\scripts\start-local.ps1
```

Open `http://127.0.0.1:8000/docs` for Swagger. Second terminal:

```powershell
cd frontend
Copy-Item .env.example .env.local
npm install
npm run dev
```

Open `http://127.0.0.1:5173`. Sign in with INGEST token, submit suspicious transaction, retry same ID, then switch to ANALYST token, refresh, select case, claim, recommend fraud. Switch to SUPERVISOR, select pending case, confirm. Switch to AUDITOR, inspect full case audit history. Normal sample returns no-review recommendation. Local role tokens change each restart; database persists. Do not reuse demo identities across AWS.

Load replay (third terminal, repository root):

```powershell
$env:INGEST_TOKEN=Read-Host 'Enter local ingest token'
.\.venv312\Scripts\python.exe scripts\replay.py --run-id showcase-001 --count 300 --workers 8
```

Repeat same run ID to exercise safe replay. Change run ID for new records. Local batch job:

```powershell
.\.venv312\Scripts\python.exe backend\batch_score.py --device cpu --input evidence\synthetic-batch.jsonl --output local-rescore.json
```

Output must not already exist. Use `docs/aws-deployment.md` for full cloud sequence. Use `docs/showcase.md` for demo and resume language. `evidence/` contains actual executed local tests, synthetic metrics, CPU benchmark and replay results. Frontend npm install could not complete in the offline build environment; no browser validation was performed. AWS, Docker and CUDA were not executed.
