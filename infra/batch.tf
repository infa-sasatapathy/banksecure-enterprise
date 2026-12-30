resource "aws_s3_bucket" "batch" {
  bucket = "banksecure-batch-${data.aws_caller_identity.this.account_id}-${var.region}"
}
resource "aws_s3_bucket_public_access_block" "batch" {
  bucket = aws_s3_bucket.batch.id
  block_public_acls = true
  block_public_policy = true
  ignore_public_acls = true
  restrict_public_buckets = true
}
resource "aws_s3_bucket_versioning" "batch" {
  bucket = aws_s3_bucket.batch.id
  versioning_configuration { status = "Enabled" }
}
resource "aws_s3_bucket_server_side_encryption_configuration" "batch" {
  bucket = aws_s3_bucket.batch.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}
resource "aws_s3_bucket_policy" "batch" {
  bucket = aws_s3_bucket.batch.id
  policy = jsonencode({Version="2012-10-17",Statement=[{Effect="Deny",Principal="*",Action="s3:*",Resource=[aws_s3_bucket.batch.arn,"${aws_s3_bucket.batch.arn}/*"],Condition={Bool={"aws:SecureTransport"="false"}}}]})
}
resource "aws_iam_role" "batch" {
  name = "banksecure-batch-pod"
  assume_role_policy = jsonencode({Version="2012-10-17",Statement=[{Effect="Allow",Principal={Service="pods.eks.amazonaws.com"},Action=["sts:AssumeRole","sts:TagSession"],Condition={StringEquals={"aws:RequestTag/kubernetes-namespace"="banksecure","aws:RequestTag/kubernetes-service-account"="banksecure-batch","aws:RequestTag/eks-cluster-name"=var.cluster_name}}}]})
}
resource "aws_iam_role_policy" "batch" {
  role = aws_iam_role.batch.id
  policy = jsonencode({Version="2012-10-17",Statement=[{Effect="Allow",Action="s3:GetObject",Resource="${aws_s3_bucket.batch.arn}/input/*"},{Effect="Allow",Action="s3:PutObject",Resource="${aws_s3_bucket.batch.arn}/output/*"}]})
}
resource "aws_eks_pod_identity_association" "batch" {
  cluster_name = var.cluster_name
  namespace = "banksecure"
  service_account = "banksecure-batch"
  role_arn = aws_iam_role.batch.arn
}
output "batch_bucket" { value = aws_s3_bucket.batch.id }
