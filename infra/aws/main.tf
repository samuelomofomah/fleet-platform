# One module, once per region. Adding a region is one line in var.regions.
module "region" {
  source   = "./modules/region"
  for_each = var.regions

  region   = each.key
  vpc_cidr = each.value
}

data "aws_caller_identity" "current" {}

# CI pushes to the primary region only. ECR copies images to the others, so each
# region can start pods even when the primary is unreachable.
resource "aws_ecr_replication_configuration" "this" {
  replication_configuration {
    rule {
      dynamic "destination" {
        for_each = setsubtract(keys(var.regions), [var.primary_region])
        content {
          region      = destination.value
          registry_id = data.aws_caller_identity.current.account_id
        }
      }
      repository_filter {
        filter      = "fleet-services"
        filter_type = "PREFIX_MATCH"
      }
    }
  }
  depends_on = [module.region]
}
