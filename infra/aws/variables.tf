variable "primary_region" {
  type    = string
  default = "ca-central-1"
}

variable "regions" {
  description = "Region name to VPC CIDR. Ranges must not overlap, so the VPCs can be peered later."
  type        = map(string)
  default = {
    "ca-central-1" = "10.10.0.0/16"
    "eu-west-1"    = "10.20.0.0/16"
  }
  validation {
    condition     = length(distinct(values(var.regions))) == length(var.regions)
    error_message = "Every region needs its own CIDR range."
  }
}

variable "github_subject_prefix" {
  description = "sub_claim_prefix from: gh api repos/OWNER/fleet-platform/actions/oidc/customization/sub"
  type        = string
  validation {
    condition     = can(regex("^repo:[^*]+/[^*]+$", var.github_subject_prefix))
    error_message = "Use the full repo:OWNER.../REPO... prefix, with no wildcards."
  }
}

variable "create_oidc_provider" {
  description = "Set to false if this AWS account already has the GitHub OIDC provider."
  type        = bool
  default     = true
}
