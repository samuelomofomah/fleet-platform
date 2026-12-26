terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
  # State stays local for the lab. A team would use an S3 backend with locking:
  # backend "s3" { bucket = "..." key = "fleet/terraform.tfstate" region = "ca-central-1" use_lockfile = true }
}

provider "aws" {
  region = var.primary_region
  default_tags { tags = { project = "fleet-platform", managed_by = "terraform" } }
}
