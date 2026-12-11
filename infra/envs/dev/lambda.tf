# infra/envs/dev/lambda.tf
# The analysis function: letter text in, JSON analysis out. No public endpoint yet:
# it can only be invoked by someone who is signed in to this account (for example from the CLI).

variable "bedrock_profile_id" {
  description = "India geographic inference profile ID. Confirm with: aws bedrock list-inference-profiles --region ap-south-1"
  type        = string
  default     = "in.anthropic.claude-haiku-4-5-20251001-v1:0"
}

locals {
  function_name = "${local.prefix}-analyse-lambda"
  repo_root     = "${path.module}/../../.."

  # "in.anthropic.claude-haiku-4-5-..." -> "anthropic.claude-haiku-4-5-..."
  bedrock_model_id = trimprefix(var.bedrock_profile_id, "in.")
  account_id       = data.aws_caller_identity.current.account_id

  # The code that goes into the function: the app package and the rules file. Tests, sample letters and the
  # tools that are only for working on your own computer (the local web page, the scan evaluation) stay out.
  dev_only_files = ["app/web.py", "app/scan_eval.py"]
  lambda_files = concat(
    [for file in fileset(local.repo_root, "app/*.py") : file if !contains(local.dev_only_files, file)],
    ["config/escalation_rules.json"],
  )
}

data "archive_file" "analyse" {
  type        = "zip"
  output_path = "${path.module}/build/${local.prefix}-analyse.zip"

  dynamic "source" {
    for_each = local.lambda_files
    content {
      filename = source.value
      content  = file("${local.repo_root}/${source.value}")
    }
  }
}

# Logs are kept briefly. The function never writes the letter text to them.
resource "aws_cloudwatch_log_group" "analyse" {
  name              = "/aws/lambda/${local.function_name}"
  retention_in_days = 14
}

data "aws_iam_policy_document" "lambda_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "analyse" {
  name               = "${local.prefix}-analyse-role"
  assume_role_policy = data.aws_iam_policy_document.lambda_trust.json
}

# Only what the function needs: write its own logs, and call ONE Bedrock model through the India profile.
# Bedrock needs three things allowed: the inference profile, and the model in the source region and in
# every destination region of the profile (ap-south-1 and ap-south-2).
data "aws_iam_policy_document" "analyse" {
  statement {
    sid       = "WriteOwnLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.analyse.arn}:*"]
  }

  statement {
    sid       = "UseTheIndiaInferenceProfile"
    actions   = ["bedrock:InvokeModel"]
    resources = ["arn:aws:bedrock:ap-south-1:${local.account_id}:inference-profile/${var.bedrock_profile_id}"]
  }

  statement {
    sid     = "UseTheModelInBothIndiaRegions"
    actions = ["bedrock:InvokeModel"]
    resources = [
      "arn:aws:bedrock:ap-south-1::foundation-model/${local.bedrock_model_id}",
      "arn:aws:bedrock:ap-south-2::foundation-model/${local.bedrock_model_id}",
    ]
    condition {
      test     = "StringEquals"
      variable = "bedrock:InferenceProfileArn"
      values   = ["arn:aws:bedrock:ap-south-1:${local.account_id}:inference-profile/${var.bedrock_profile_id}"]
    }
  }
}

resource "aws_iam_role_policy" "analyse" {
  name   = "${local.prefix}-analyse-policy"
  role   = aws_iam_role.analyse.id
  policy = data.aws_iam_policy_document.analyse.json
}

resource "aws_lambda_function" "analyse" {
  function_name = local.function_name
  role          = aws_iam_role.analyse.arn
  runtime       = "python3.13"
  handler       = "app.handler.lambda_handler"
  timeout       = 60
  memory_size   = 256

  filename         = data.archive_file.analyse.output_path
  source_code_hash = data.archive_file.analyse.output_base64sha256

  environment {
    variables = {
      MODEL_ID = var.bedrock_profile_id
    }
  }

  depends_on = [aws_cloudwatch_log_group.analyse, aws_iam_role_policy.analyse]
}

output "analyse_function_name" {
  value = aws_lambda_function.analyse.function_name
}