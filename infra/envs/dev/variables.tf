# infra/envs/dev/variables.tf
# One naming rule for every AWS resource:  <environment>-<app>-<purpose>-<type>
#   dev-claimhelper-analyse-lambda      dev-claimhelper-analyse-role      dev-claimhelper-uploads-s3-<account-id>
# Lower case, one hyphen between the parts, so the name can always be split into its parts.

variable "environment" {
  description = "The environment: dev, test or prod."
  type        = string
  default     = "dev"

  validation {
    condition     = contains(["dev", "test", "prod"], var.environment)
    error_message = "environment must be dev, test or prod."
  }
}

variable "app" {
  description = "The app's short name, lower case letters and digits only (no hyphen, so it stays one part of the name)."
  type        = string
  default     = "claimhelper"

  validation {
    condition     = can(regex("^[a-z0-9]+$", var.app))
    error_message = "app must contain only lower case letters and digits."
  }
}

locals {
  prefix = "${var.environment}-${var.app}"
}