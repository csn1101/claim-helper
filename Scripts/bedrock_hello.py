"""The smallest possible Bedrock test: send one short prompt and print the reply.

Run from the project root, with the venv active and after:  aws sso login --profile claim-dev
    $env:AWS_PROFILE = "claim-dev"
    python scripts/bedrock_hello.py
    python scripts/bedrock_hello.py <model-id>        (to try a different model)
"""
import sys

import boto3
from botocore.config import Config

DEFAULT_MODEL_ID = "in.anthropic.claude-haiku-4-5-20251001-v1:0"
model_id = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_MODEL_ID

client = boto3.client("bedrock-runtime", region_name="ap-south-1", config=Config(read_timeout=60))

response = client.converse(
    modelId=model_id,
    messages=[{"role": "user", "content": [{"text": "Reply with the single word: ready"}]}],
    inferenceConfig={"maxTokens": 20, "temperature": 0},
)

print("Model reply:", response["output"]["message"]["content"][0]["text"])
print("Tokens used:", response["usage"])
