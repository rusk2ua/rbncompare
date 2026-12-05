#!/usr/bin/env bash
# Publish an edited calendar/contests.json without a full redeploy.
#   ./update-calendar.sh
set -euo pipefail
cd "$(dirname "$0")"
REGION="${AWS_REGION:-us-east-2}"
STACK_NAME="${STACK_NAME:-rbncompare}"
python3 tools/check_calendar.py calendar/contests.json
cp calendar/contests.json backend/app/data/contests.json
BUCKET=$(aws cloudformation describe-stacks --region "$REGION" --stack-name "$STACK_NAME" \
  --query "Stacks[0].Outputs[?OutputKey=='DataBucketName'].OutputValue" --output text)
aws s3 cp calendar/contests.json "s3://$BUCKET/calendar/contests.json" --content-type application/json --region "$REGION"
echo "Calendar published. (The copy built into the Lambda image updates on the next ./deploy.sh.)"
