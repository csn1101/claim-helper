# infra/envs/dev/terraform.tf
# Terraform settings, remote state backend and AWS provider for the dev environment.
#
# The account is chosen by the AWS_PROFILE environment variable (locally) or by the
# role GitHub Actions assumes (later). No profile name is written in this code.

terraform {
  required_version = ">= 1.11"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.0"
    }
  }

  # Backend blocks cannot use variables, so the names are written out.
  # Replace REPLACE_WITH_ACCOUNT_ID with the 12-digit account number, exactly as printed by
  # infra/bootstrap/create-state-bucket.ps1.
  backend "s3" {
    bucket       = "dev-claimhelper-tfstate-s3-238038669096"
    key          = "claimhelper/dev/terraform.tfstate"
    region       = "ap-south-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = "ap-south-1"

  default_tags {
    tags = {
      project    = var.app
      env        = var.environment
      managed_by = "terraform"
    }
  }
}