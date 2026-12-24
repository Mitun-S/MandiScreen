"""AWS Lambda: once a day, copy the last good refresh (prices and pages) from GitHub to S3, so a second copy exists.

Handler: deploy.aws_lambda.handler. Package: this repository's server/ and deploy/ folders with httpx (boto3 is already there).
Settings: PAGES_URL (the release folder), MIRROR_TO=s3://<bucket>/<folder>. Schedule it with EventBridge: cron(30 17 * * ? *).
The role needs s3:PutObject and s3:GetObject on that folder, and s3:ListBucket so a missing file reads as "not there".
"""
from __future__ import annotations

import os
from typing import Any

from server import cloud


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return cloud.mirror(os.environ["PAGES_URL"], cloud.storage(os.environ["MIRROR_TO"]))
