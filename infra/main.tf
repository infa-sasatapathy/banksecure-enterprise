terraform {
  required_version = ">= 1.5.0"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.0" }
  }
}
provider "aws" { region = var.region }
variable "region" { default = "us-east-1" }
variable "cluster_name" { default = "banksecure-enterprise" }
variable "private_subnet_ids" { type = list(string) }
variable "amplify_origin" { type = string }
variable "listener_arn" {
  type = string
  default = ""
}
variable "github_repo" { type = string }
variable "github_oidc_provider_arn" {
  type = string
  default = ""
}
data "aws_eks_cluster" "this" { name = var.cluster_name }
data "aws_caller_identity" "this" {}
locals { vpc = data.aws_eks_cluster.this.vpc_config[0].vpc_id }
resource "aws_ecr_repository" "api" {
  name = "banksecure-api"
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration { scan_on_push = true }
  force_delete = false
}
resource "aws_dynamodb_table" "predictions" {
  name = "banksecure-ledger-v2"
  billing_mode = "PAY_PER_REQUEST"
  hash_key = "pk"
  range_key = "sk"
  attribute {
    name = "pk"
    type = "S"
  }
  attribute {
    name = "sk"
    type = "S"
  }
  point_in_time_recovery { enabled = true }
  deletion_protection_enabled = true
  server_side_encryption { enabled = true }
}
resource "aws_iam_role" "pod" {
  name = "banksecure-pod"
  assume_role_policy = jsonencode({Version="2012-10-17",Statement=[{Effect="Allow",Principal={Service="pods.eks.amazonaws.com"},Action=["sts:AssumeRole","sts:TagSession"],Condition={StringEquals={"aws:RequestTag/kubernetes-namespace"="banksecure","aws:RequestTag/kubernetes-service-account"="banksecure-api","aws:RequestTag/eks-cluster-name"=var.cluster_name}}}]})
}
resource "aws_iam_role_policy" "pod" {
  role = aws_iam_role.pod.id
  policy = jsonencode({Version="2012-10-17",Statement=[{Effect="Allow",Action=["dynamodb:GetItem","dynamodb:Query","dynamodb:PutItem"],Resource=aws_dynamodb_table.predictions.arn}]})
}
resource "aws_eks_pod_identity_association" "api" {
  cluster_name = var.cluster_name
  namespace = "banksecure"
  service_account = "banksecure-api"
  role_arn = aws_iam_role.pod.arn
  depends_on = [aws_iam_role_policy.pod]
}
resource "aws_cognito_user_pool" "analysts" {
  name = "banksecure-analysts"
  username_attributes = ["email"]
  auto_verified_attributes = ["email"]
  admin_create_user_config { allow_admin_create_user_only = true }
  mfa_configuration = "ON"
  software_token_mfa_configuration { enabled = true }
  deletion_protection = "ACTIVE"
}
resource "aws_cognito_user_pool_client" "web" {
  name = "banksecure-web"
  user_pool_id = aws_cognito_user_pool.analysts.id
  generate_secret = false
  explicit_auth_flows = ["ALLOW_USER_SRP_AUTH","ALLOW_REFRESH_TOKEN_AUTH"]
  prevent_user_existence_errors = "ENABLED"
}
resource "aws_security_group" "link" {
  name = "banksecure-vpc-link"
  vpc_id = local.vpc
}
resource "aws_security_group" "alb" {
  name = "banksecure-internal-alb"
  vpc_id = local.vpc
}
resource "aws_vpc_security_group_ingress_rule" "alb" {
  security_group_id = aws_security_group.alb.id
  referenced_security_group_id = aws_security_group.link.id
  ip_protocol = "tcp"
  from_port = 443
  to_port = 443
}
resource "aws_vpc_security_group_egress_rule" "link" {
  security_group_id = aws_security_group.link.id
  referenced_security_group_id = aws_security_group.alb.id
  ip_protocol = "tcp"
  from_port = 443
  to_port = 443
}
resource "aws_vpc_security_group_egress_rule" "alb" {
  security_group_id = aws_security_group.alb.id
  cidr_ipv4 = "0.0.0.0/0"
  ip_protocol = "-1"
}
resource "aws_apigatewayv2_api" "http" {
  name = "banksecure-api"
  protocol_type = "HTTP"
  cors_configuration {
    allow_origins = [var.amplify_origin]
    allow_methods = ["GET","POST","OPTIONS"]
    allow_headers = ["authorization","content-type"]
    max_age = 300
  }
}
resource "aws_apigatewayv2_stage" "default" {
  api_id = aws_apigatewayv2_api.http.id
  name = "$default"
  auto_deploy = true
  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.api.arn
    format = jsonencode({requestId="$context.requestId",route="$context.routeKey",status="$context.status",latency="$context.responseLatency"})
  }
  default_route_settings {
    throttling_burst_limit = 20
    throttling_rate_limit = 10
  }
}
resource "aws_apigatewayv2_authorizer" "jwt" {
  api_id = aws_apigatewayv2_api.http.id
  name = "analyst-cognito"
  authorizer_type = "JWT"
  identity_sources = ["$request.header.Authorization"]
  jwt_configuration {
    audience = [aws_cognito_user_pool_client.web.id]
    issuer = "https://cognito-idp.${var.region}.amazonaws.com/${aws_cognito_user_pool.analysts.id}"
  }
}
resource "aws_apigatewayv2_vpc_link" "link" {
  count = var.listener_arn == "" ? 0 : 1
  name = "banksecure-link"
  security_group_ids = [aws_security_group.link.id]
  subnet_ids = var.private_subnet_ids
}
resource "aws_apigatewayv2_integration" "alb" {
  count = var.listener_arn == "" ? 0 : 1
  api_id = aws_apigatewayv2_api.http.id
  integration_type = "HTTP_PROXY"
  integration_method = "ANY"
  integration_uri = var.listener_arn
  connection_type = "VPC_LINK"
  connection_id = aws_apigatewayv2_vpc_link.link[0].id
  payload_format_version = "1.0"
  request_parameters = { "overwrite:path" = "$request.path" }
  tls_config { server_name_to_verify = var.origin_tls_name }
}
resource "aws_apigatewayv2_route" "predict" {
  for_each = var.listener_arn == "" ? toset([]) : toset(["GET /v1/me","POST /v1/transactions","GET /v1/transactions","GET /v1/cases","GET /v1/cases/{case_id}/audit","POST /v1/cases/{case_id}/actions"])
  api_id = aws_apigatewayv2_api.http.id
  route_key = each.value
  target = "integrations/${aws_apigatewayv2_integration.alb[0].id}"
  authorization_type = "JWT"
  authorizer_id = aws_apigatewayv2_authorizer.jwt.id
  authorization_scopes = ["aws.cognito.signin.user.admin"]
}
resource "aws_iam_openid_connect_provider" "github" {
  count = var.github_oidc_provider_arn == "" ? 1 : 0
  url = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}
resource "aws_iam_role" "ci" {
  name = "banksecure-github-ecr"
  assume_role_policy = jsonencode({Version="2012-10-17",Statement=[{Effect="Allow",Principal={Federated=var.github_oidc_provider_arn != "" ? var.github_oidc_provider_arn : aws_iam_openid_connect_provider.github[0].arn},Action="sts:AssumeRoleWithWebIdentity",Condition={StringEquals={"token.actions.githubusercontent.com:aud"="sts.amazonaws.com","token.actions.githubusercontent.com:sub"="repo:${var.github_repo}:ref:refs/heads/main"}}}]})
}
resource "aws_iam_role_policy" "ci" {
  role = aws_iam_role.ci.id
  policy = jsonencode({Version="2012-10-17",Statement=[{Effect="Allow",Action="ecr:GetAuthorizationToken",Resource="*"},{Effect="Allow",Action=["ecr:BatchCheckLayerAvailability","ecr:InitiateLayerUpload","ecr:UploadLayerPart","ecr:CompleteLayerUpload","ecr:PutImage","ecr:BatchGetImage","ecr:GetDownloadUrlForLayer"],Resource=aws_ecr_repository.api.arn}]})
}
output "api_url" { value = aws_apigatewayv2_api.http.api_endpoint }
output "user_pool_id" { value = aws_cognito_user_pool.analysts.id }
output "user_pool_client_id" { value = aws_cognito_user_pool_client.web.id }
output "alb_sg" { value = aws_security_group.alb.id }
output "ecr_uri" { value = aws_ecr_repository.api.repository_url }
output "github_role_arn" { value = aws_iam_role.ci.arn }

variable "origin_tls_name" { type = string }
resource "aws_cognito_user_group" "roles" {
  for_each = toset(["ingest","analyst","supervisor","auditor"])
  name = each.key
  user_pool_id = aws_cognito_user_pool.analysts.id
}
output "cognito_issuer" { value = "https://cognito-idp.${var.region}.amazonaws.com/${aws_cognito_user_pool.analysts.id}" }
output "table_name" { value = aws_dynamodb_table.predictions.name }
resource "aws_cloudwatch_log_group" "api" {
  name = "/aws/apigateway/banksecure-enterprise"
  retention_in_days = 90
}
