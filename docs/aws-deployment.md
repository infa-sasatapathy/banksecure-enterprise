# AWS deployment runbook (personal sandbox only)

All cloud steps are supplied but not executed. Read production gates. Budget alerts are not a hard spending cap; 3 CPU nodes, HA NAT gateways, ALB, EKS and GPU cost money. Use `us-east-1` as chosen demo region. Confirm account and region before each change; never use employer account or data. Use SSO/temporary credentials. Bash examples (Git Bash on Windows). No AWS keys in repo. Create private repo `banksecure-enterprise`; commit code including the approved synthetic checkpoint, not credentials, local databases or state. Check Git status before push. Review direct dependencies, update and lock them before public deployment.

## 1. Prereqs and EKS
Install AWS CLI v2, eksctl, kubectl (supported cluster skew), Helm, Terraform, Git. Verify `aws sts get-caller-identity`. Set `AWS_REGION=us-east-1`. Configure cost budget. Replace `REPLACE_ADMIN_PUBLIC_IP` in `infra/cluster.yaml` with your public IPv4, choose a currently standard-supported EKS version if needed. Worker nodes private; admin API endpoint private plus IP-restricted public. This is not a fully private production control plane. HA NAT is costly; for a lab reduce only after acknowledging reduced resiliency.

```bash
aws sts get-caller-identity
 eksctl create cluster -f infra/cluster.yaml
aws eks update-kubeconfig --name banksecure-enterprise --region us-east-1
kubectl get nodes -L workload
kubectl -n kube-system get ds eks-pod-identity-agent
```

Install AWS Load Balancer Controller using matching chart/IAM policy and official Helm instructions: https://docs.aws.amazon.com/eks/latest/userguide/lbc-helm.html . Use cluster name and VPC ID. Verify controller rollout. Install metrics-server using supported EKS add-on or upstream Helm; confirm `kubectl top nodes` before HPA. Nodes do not automatically scale from HPA alone; install/configure Cluster Autoscaler or Karpenter with approved permissions and test scale-out before claiming autoscaling. Create an ACM public certificate in us-east-1 for your controlled domain (e.g. origin.example.com), validate DNS and record cert ARN. Gateway verifies this DNS name against cert even though internal ALB has AWS-generated DNS. No public ALB is needed.

## 2. Terraform first pass
Copy `infra/terraform.tfvars.example` to `infra/terraform.tfvars`; fill private subnet IDs in >=2 AZs, repo owner/name, origin TLS name, eventual Amplify URL (temporary exact HTTPS origin if not known), leave listener ARN empty. If GitHub OIDC provider exists supply its ARN. Configure encrypted remote state/locking before team use; local state only for sandbox. Names fixed per account; separate accounts for environments. Terraform not validated here, run init/validate/plan and inspect. Do not apply blindly.

```bash
cd infra
terraform init
terraform fmt
terraform validate
terraform plan -out=planfile
terraform apply planfile
terraform output
cd ..
```

Creates ECR, DynamoDB, user pool/client/groups, Pod Identity roles, S3 batch bucket, API Gateway, logging, VPC link/ALB security groups, CI role. No public API routes until listener is supplied. Table/pool deletion protection is deliberate. S3 versioning means nonempty buckets cannot be deleted without explicit cleanup.

## 3. CI + EKS deployment
Set GitHub Actions variable `AWS_ROLE_ARN` to `github_role_arn`. Run backend workflow on main. It verifies model hash, runs tests, builds and pushes CPU image with immutable tag; GPU build is optional dispatch input. Scan-on-push does not block release: review ECR findings and apply org security gates before deployment. Frontend workflow installs/builds/audits; generate lockfile locally and commit, then use npm ci. Replace `REPLACE_ECR_URI` and `REPLACE_CPU_TAG` in base kustomization; replace `REPLACE_ALB_SG`, `REPLACE_ACM_ARN`, `REPLACE_ISSUER`, `REPLACE_CLIENT_ID` in deployment.yaml with Terraform/ACM outputs. For stronger release integrity promote immutable digest. Verify all placeholders resolved.

```bash
kubectl kustomize k8s/base
kubectl apply -k k8s/base
kubectl -n banksecure rollout status deploy/banksecure-api
kubectl -n banksecure get pod,svc,ingress,hpa,pdb
kubectl -n banksecure port-forward svc/banksecure-api 8000:80
```

Check /health, /ready, /metrics locally through port-forward, not public routes. Confirm unauthenticated /v1/cases returns 401. In AWS console find exact internal ALB, HTTPS:443 listener ARN, check target group healthy. Confirm ALB ingress permits only VPC Link security group. ALB→pod remains HTTP (production gap). Update listener_arn in tfvars and reapply. Confirm VPC link AVAILABLE and unauthorized request 401. `curl -i "$API_URL/v1/cases"` should not succeed. Use actual auth tests rather than header injection.

## 4. Amplify + Cognito
In Cognito create four distinct sandbox users, one per ingest/analyst/supervisor/auditor group; admin-create only and configure TOTP MFA at first sign-in. Never combine roles for the normal demo. In Amplify Hosting create app from GitHub repository/main, use root amplify.yml (do not choose monorepo app root). Add VITE_API_URL, VITE_USER_POOL_ID, VITE_USER_POOL_CLIENT_ID from Terraform outputs. These are public configuration, not secrets. Deploy. Copy actual Amplify HTTPS origin (no trailing slash) to tfvars and apply so CORS only allows that origin. Use customHttp.yml headers. Check login/MFA, deny wrong roles, demonstrate full case lifecycle, retry, refresh and persisted ledger. No token screenshots. Verify API Gateway access logs, model hash and audit.

## 5. GitOps and monitoring
Install Argo CD via official release docs, keep UI private, rotate bootstrap admin password, set repo read-only credentials securely. Update `gitops/application.yaml` repoURL, apply Application, review diff and sync manually after approval. No auto-prune initially. Revert manifest commit and sync to roll back. HPA replica drift ignored. For observability install kube-prometheus-stack with namespace selectors including banksecure and PodMonitor/PrometheusRule selectors accepting supplied resources (configure values per chart); apply observability/monitoring.yaml. Check targets and test alert routing with synthetic failures, configure Alertmanager destinations; not supplied credentials. Metrics have low-cardinality labels. API Gateway logs configured; cluster logs/CloudWatch agent, dashboards and SIEM routing are institutional extensions. Monitor request p95/error rates, case age, decision counts and store errors; synthetic model drift monitoring requires labels.

## 6. GPU batch rescoring
Confirm quota and region capacity, create GPU node group only when needed, verify actual GPU allocatable. Use AL2023 NVIDIA accelerated AMI and AWS device-plugin instructions (https://docs.aws.amazon.com/eks/latest/userguide/device-management-nvidia-dra-device-plugin.html). Ensure plugin tolerates GPU taint. Dispatch backend workflow gpu=true and use immutable GPU URI/tag; same model bytes as CPU.

```bash
 eksctl create nodegroup -f infra/gpu-nodegroup.yaml
kubectl get nodes -l workload=gpu -o custom-columns='NAME:.metadata.name,GPU:.status.allocatable.nvidia\.com/gpu'
```

Replace `REPLACE_GPU_IMAGE` in both benchmark manifests and `REPLACE_BATCH_BUCKET` in batch-job.yaml. Upload only synthetic sample to bucket using admin sandbox identity:

```bash
aws s3 cp evidence/synthetic-batch.jsonl s3://YOUR_BATCH_BUCKET/input/synthetic-batch.jsonl
kubectl apply -f k8s/benchmark/job.yaml
kubectl -n banksecure logs job/banksecure-gpu-benchmark -f
kubectl apply -f k8s/benchmark/batch-job.yaml
kubectl -n banksecure logs job/banksecure-gpu-rescore-v1 -f
aws s3 cp s3://YOUR_BATCH_BUCKET/output/rescore-v1.json ./gpu-result.json
```

Verify count=100, same input/model digest as local evidence; score tolerances can vary by float hardware, especially near thresholds. New output key for each run; conditional overwrite rejected. No online decisions modified. Compare throughput/p95 with CPU evidence using equivalent hardware/runs; do not claim speedup without measurements. Delete GPU node group when done after Job completion and logs capture; verify costs.

## 7. Cleanup
Do not run cleanup against anything except verified personal sandbox account/cluster. Remove GitOps Application first without unintentionally cascading shared resources, delete demo ingress and wait for ALB/controller cleanup, remove API integrations via Terraform with listener_arn empty. Remove batch objects/versions only after exporting wanted evidence, remove images if needed, explicitly disable deletion protections for demo table/user pool through reviewed Terraform changes. Run `terraform plan -destroy` and inspect; only then destroy dedicated resources. Shared OIDC provider must be preserved. Delete EKS cluster via eksctl after dependencies removed. Delete Amplify app separately, remove cert only if dedicated, check remaining NAT/LB/EBS/log groups and bills. Never disable real data protections for cleanup.
