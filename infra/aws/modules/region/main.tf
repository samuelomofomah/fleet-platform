# Everything here is free while idle: no NAT gateway, load balancer or EKS cluster.
terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

variable "region" { type = string }
variable "vpc_cidr" { type = string }

data "aws_availability_zones" "available" {
  region = var.region
  state  = "available"
  filter {
    name   = "opt-in-status"
    values = ["opt-in-not-required"]
  }
}

locals {
  azs = slice(data.aws_availability_zones.available.names, 0, 3)
}

resource "aws_vpc" "this" {
  region               = var.region
  cidr_block           = var.vpc_cidr
  enable_dns_hostnames = true
  tags                 = { Name = "fleet-${var.region}" }
}

# The default security group allows traffic between its members. Empty it, so
# nothing gets access by accident.
resource "aws_default_security_group" "this" {
  region = var.region
  vpc_id = aws_vpc.this.id
}

resource "aws_subnet" "private" {
  for_each          = { for i, az in local.azs : az => i }
  region            = var.region
  vpc_id            = aws_vpc.this.id
  availability_zone = each.key
  cidr_block        = cidrsubnet(var.vpc_cidr, 4, each.value)
  tags              = { Name = "fleet-private-${each.key}" }
}

resource "aws_route_table" "private" {
  region = var.region
  vpc_id = aws_vpc.this.id
  tags   = { Name = "fleet-private-${var.region}" }
}

resource "aws_route_table_association" "private" {
  for_each       = aws_subnet.private
  region         = var.region
  subnet_id      = each.value.id
  route_table_id = aws_route_table.private.id
}

# Private route to S3, where ECR keeps image layers. Gateway endpoints are free.
resource "aws_vpc_endpoint" "s3" {
  region            = var.region
  vpc_id            = aws_vpc.this.id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.private.id]
}

resource "aws_ecr_repository" "services" {
  region               = var.region
  name                 = "fleet-services"
  image_tag_mutability = "IMMUTABLE" # a tag can never be moved to different code
  force_delete         = true        # lab only, so destroy works
  image_scanning_configuration { scan_on_push = true }
}

resource "aws_ecr_lifecycle_policy" "services" {
  region     = var.region
  repository = aws_ecr_repository.services.name
  policy = jsonencode({ rules = [{
    rulePriority = 1
    description  = "Keep the last 5 images"
    selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 5 }
    action       = { type = "expire" }
  }] })
}

output "repository_arn" { value = aws_ecr_repository.services.arn }
output "repository_url" { value = aws_ecr_repository.services.repository_url }
output "vpc_id" { value = aws_vpc.this.id }
