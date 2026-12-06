#!/usr/bin/env bash
# Deploy rbncompare to AWS (default: rbncompare.microwavedx.com, us-east-2, stack "rbncompare").
#
#   ./deploy.sh
#
# Optional settings (environment variables):
#   DOMAIN_NAME=rbncompare.microwavedx.com  custom host name (needs a Route 53 hosted zone); set to "" for none
#   HOSTED_ZONE_ID=Z0123...                 skip the automatic hosted-zone lookup
#   CERT_ARN=arn:aws:acm:us-east-1:...      use an existing us-east-1 certificate
#   ALERT_EMAIL=you@example.com             budget alerts, error alarms and the monthly report. Default: this
#                                           stack's current address, else the 10 GHz stack's (arrl-10ghz-web)
#   APP_BUDGET_USD=20                       monthly budget for this app (resources tagged app=$APP_TAG)
#   RETENTION_DAYS=30                       days before job outputs and Cabrillo logs are deleted
#   RESERVED_CONCURRENCY=2                  ingest/analysis concurrency cap (auto-detected if unset)
#   KEEP_IMAGES=3                           Lambda image versions to keep in ECR
#   AWS_REGION=us-east-2  STACK_NAME=rbncompare  APP_TAG=rbncompare  AWS_PROFILE=...
#
# Needs: AWS CLI v2, AWS SAM CLI, Python 3, and a running Docker to build the Lambda image.
set -euo pipefail
cd "$(dirname "$0")"

REGION="${AWS_REGION:-us-east-2}"
STACK_NAME="${STACK_NAME:-rbncompare}"
APP_TAG="${APP_TAG:-rbncompare}"
DOMAIN_NAME="${DOMAIN_NAME-rbncompare.microwavedx.com}"
CERT_STACK_NAME="${STACK_NAME}-cert"

say()  { printf '\n==> %s\n' "$*"; }
fail() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

# ------------------------------------------------------------------ checks
command -v aws >/dev/null     || fail "AWS CLI not found (https://aws.amazon.com/cli/)."
command -v sam >/dev/null     || fail "AWS SAM CLI not found (brew install aws-sam-cli)."
command -v python3 >/dev/null || fail "python3 not found."
command -v docker >/dev/null  || fail "Docker not found -- it's needed to build the Lambda image."
docker info >/dev/null 2>&1   || fail "Docker is installed but not running. Start Docker Desktop and retry."
if [[ -z "${DOCKER_HOST:-}" && ! -S /var/run/docker.sock ]]; then
  DOCKER_HOST=$(docker context inspect --format '{{.Endpoints.docker.Host}}' 2>/dev/null || true)
  [[ -n "$DOCKER_HOST" ]] && export DOCKER_HOST && echo "Using Docker at $DOCKER_HOST"
fi
ACCOUNT=$(aws sts get-caller-identity --query Account --output text 2>/dev/null) \
  || fail "AWS credentials not configured. Run 'aws configure' (or 'aws sso login')."
[[ "$APP_TAG" =~ ^[A-Za-z0-9._-]{1,64}$ ]] || fail "APP_TAG may use only letters, digits, '.', '_' and '-'."

say "Checking the contest calendar"
python3 tools/check_calendar.py calendar/contests.json
cp calendar/contests.json backend/app/data/contests.json

say "Deploying stack '$STACK_NAME' (cost tag app=$APP_TAG) to account $ACCOUNT in $REGION"

# ------------------------------------------------------------------ alert email
# Changing the address replaces the budget, which fails because it has a fixed name; so reuse the stack's
# current address and refuse a different one (see the 10 GHz deploy.sh for the full story).
stack_param() {  # stack, parameter -> value ("" if the stack or parameter doesn't exist)
  local out err
  err=$(mktemp)
  if out=$(aws cloudformation describe-stacks --region "$REGION" --stack-name "$1" \
      --query "Stacks[0].Parameters[?ParameterKey=='$2'].ParameterValue | [0]" --output text 2>"$err"); then
    rm -f "$err"; [[ "$out" == "None" ]] && out=""; printf '%s' "$out"
  elif grep -q "does not exist" "$err"; then
    rm -f "$err"; printf ''
  else
    cat "$err" >&2; rm -f "$err"; return 1
  fi
}
current_email=$(stack_param "$STACK_NAME" AlertEmail) || fail "Could not read the stack's parameters."
if [[ -n "$current_email" ]]; then
  if [[ -z "${ALERT_EMAIL:-}" ]]; then
    ALERT_EMAIL="$current_email"
  elif [[ "$(printf %s "$ALERT_EMAIL" | tr 'A-Z' 'a-z')" != "$(printf %s "$current_email" | tr 'A-Z' 'a-z')" ]]; then
    fail "ALERT_EMAIL differs from the stack's current alert email ($current_email); changing it would fail.
       Re-run with ALERT_EMAIL=$current_email, or leave ALERT_EMAIL out."
  fi
elif [[ -z "${ALERT_EMAIL:-}" ]]; then
  ALERT_EMAIL=$(stack_param arrl-10ghz-web AlertEmail || true)
  [[ -n "$ALERT_EMAIL" ]] && echo "    using the 10 GHz stack's alert email: $ALERT_EMAIL"
fi
[[ -n "${ALERT_EMAIL:-}" ]] || echo "NOTE: no ALERT_EMAIL -- the budget, alarms and monthly report are skipped."

# ------------------------------------------------------------------ custom domain
if [[ -n "$DOMAIN_NAME" ]]; then
  if [[ -z "${HOSTED_ZONE_ID:-}" ]]; then
    say "Looking up the Route 53 hosted zone for $DOMAIN_NAME"
    candidate="$DOMAIN_NAME"
    while [[ "$candidate" == *.* ]]; do
      found=$(aws route53 list-hosted-zones-by-name --dns-name "$candidate" --max-items 1 \
        --query "HostedZones[?Name=='${candidate}.' && Config.PrivateZone==\`false\`].Id | [0]" --output text)
      if [[ -n "$found" && "$found" != "None" ]]; then HOSTED_ZONE_ID="${found##*/}"; break; fi
      candidate="${candidate#*.}"
    done
    [[ -n "${HOSTED_ZONE_ID:-}" ]] || fail "No public Route 53 hosted zone found for $DOMAIN_NAME. Set HOSTED_ZONE_ID."
    echo "    hosted zone: $HOSTED_ZONE_ID ($candidate)"
  fi
  if [[ -z "${CERT_ARN:-}" ]]; then
    say "Creating/updating the ACM certificate in us-east-1 (DNS validation can take a few minutes)"
    aws cloudformation deploy --region us-east-1 --stack-name "$CERT_STACK_NAME" \
      --template-file certificate.yaml --no-fail-on-empty-changeset --tags "app=$APP_TAG" \
      --parameter-overrides "AppTag=$APP_TAG" "DomainName=$DOMAIN_NAME" "HostedZoneId=$HOSTED_ZONE_ID"
    CERT_ARN=$(aws cloudformation describe-stacks --region us-east-1 --stack-name "$CERT_STACK_NAME" \
      --query "Stacks[0].Outputs[?OutputKey=='CertificateArn'].OutputValue" --output text)
    echo "    certificate: $CERT_ARN"
  fi
fi

# ------------------------------------------------------------------ concurrency cap
if [[ -z "${RESERVED_CONCURRENCY:-}" ]]; then
  limit=$(aws lambda get-account-settings --region "$REGION" --query AccountLimit.ConcurrentExecutions --output text)
  if (( limit >= 100 )); then RESERVED_CONCURRENCY=2; else RESERVED_CONCURRENCY=0
    echo "NOTE: this account's Lambda concurrency limit is $limit, too low to reserve any; the daily quotas still apply."
  fi
fi

# ------------------------------------------------------------------ backend
say "Building the Lambda container image"
sam build

say "Deploying the CloudFormation stack"
params=("AppTag=$APP_TAG" "ReservedConcurrency=$RESERVED_CONCURRENCY" "AppBudgetUsd=${APP_BUDGET_USD:-20}"
        "ResultRetentionDays=${RETENTION_DAYS:-30}")
[[ -n "$DOMAIN_NAME" ]]          && params+=("DomainName=$DOMAIN_NAME" "CertificateArn=$CERT_ARN" "HostedZoneId=$HOSTED_ZONE_ID")
[[ -n "${ALERT_EMAIL:-}" ]]      && params+=("AlertEmail=$ALERT_EMAIL")
output() {
  aws cloudformation describe-stacks --region "$REGION" --stack-name "$STACK_NAME" \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text
}
if [[ -z "$DOMAIN_NAME" ]]; then
  # Without a custom domain, sign-in returns to the CloudFront URL, known only after the first deploy.
  cf=$(output CloudFrontURL 2>/dev/null || true)
  [[ -n "$cf" && "$cf" != "None" ]] && params+=("SiteUrl=$cf/")
fi
sam deploy --stack-name "$STACK_NAME" --region "$REGION" --tags "app=$APP_TAG" --parameter-overrides "${params[@]}"
if [[ -z "$DOMAIN_NAME" && -z "${cf:-}" ]]; then
  say "Second pass: pointing sign-in at the new CloudFront URL"
  params+=("SiteUrl=$(output CloudFrontURL)/")
  sam deploy --stack-name "$STACK_NAME" --region "$REGION" --tags "app=$APP_TAG" --parameter-overrides "${params[@]}"
fi
SITE_BUCKET=$(output WebsiteBucketName)
DATA_BUCKET=$(output DataBucketName)
DISTRIBUTION=$(output DistributionId)
URL=$(output WebsiteURL)

say "Publishing the contest calendar"
aws s3 cp calendar/contests.json "s3://$DATA_BUCKET/calendar/contests.json" --content-type application/json \
  --region "$REGION" >/dev/null

# ------------------------------------------------------------------ frontend
say "Uploading the website to s3://$SITE_BUCKET"
build=$(mktemp -d)
cp -R frontend/. "$build/"
cat > "$build/config.js" <<EOF
// Written by deploy.sh on $(date -u +%Y-%m-%d).
window.RBNCOMPARE_CONFIG = {
  region: "$REGION",
  userPoolId: "$(output UserPoolId)",
  clientId: "$(output UserPoolClientId)",
  cognitoDomain: "$(output CognitoDomain)"
};
EOF
# stats/data.json and stats/bg.json are written by the stats function, not deployed: never delete them.
aws s3 sync "$build/" "s3://$SITE_BUCKET/" --delete --exclude "*.html" --exclude "config.js" \
  --exclude "stats/data.json" --exclude "stats/bg.json" --cache-control "public, max-age=300" --region "$REGION"
aws s3 cp "$build/config.js" "s3://$SITE_BUCKET/config.js" --cache-control "no-cache" \
  --content-type "application/javascript" --region "$REGION"
aws s3 sync "$build/" "s3://$SITE_BUCKET/" --exclude "*" --include "*.html" --cache-control "no-cache" \
  --content-type "text/html; charset=utf-8" --region "$REGION"
rm -rf "$build"

say "Invalidating the CloudFront cache"
aws cloudfront create-invalidation --distribution-id "$DISTRIBUTION" --paths "/*" --query Invalidation.Id --output text

say "Refreshing the stats dashboard"
stats_out="$(mktemp)"
if aws lambda invoke --region "$REGION" --function-name "$(output StatsFunctionName)" "$stats_out" >/dev/null 2>&1; then
  echo "    $URL/stats/ updated ($(cat "$stats_out"))"
else
  echo "WARNING: couldn't refresh the stats now; the hourly job will."
fi
rm -f "$stats_out"

# ------------------------------------------------------------------ cost housekeeping
tidy_images() {
  local fn image_uri repo repo_arn keep="${KEEP_IMAGES:-3}"
  for fn in ApiFunction IngestFunction AnalysisFunction ReportFunction StatsFunction; do
    image_uri=$(aws lambda get-function --region "$REGION" --function-name \
      "$(aws cloudformation describe-stack-resource --region "$REGION" --stack-name "$STACK_NAME" \
          --logical-resource-id "$fn" --query StackResourceDetail.PhysicalResourceId --output text)" \
      --query Code.ImageUri --output text) || return 1
    repo=${image_uri#*/}; repo=${repo%%@*}; repo=${repo%%:*}
    repo_arn=$(aws ecr describe-repositories --region "$REGION" --repository-names "$repo" \
      --query 'repositories[0].repositoryArn' --output text) || return 1
    aws ecr put-lifecycle-policy --region "$REGION" --repository-name "$repo" \
      --lifecycle-policy-text "{\"rules\":[{\"rulePriority\":1,\"description\":\"Keep the newest $keep images\",\"selection\":{\"tagStatus\":\"any\",\"countType\":\"imageCountMoreThan\",\"countNumber\":$keep},\"action\":{\"type\":\"expire\"}}]}" \
      >/dev/null || return 1
    aws ecr tag-resource --region "$REGION" --resource-arn "$repo_arn" --tags "Key=app,Value=$APP_TAG" || return 1
  done
  echo "    image repositories: keeping the newest $keep images"
}
say "Tidying the Lambda image repositories"
tidy_images || echo "WARNING: couldn't set the image cleanup rule; the site is deployed, rerun ./deploy.sh later."

if aws ce update-cost-allocation-tags-status --region us-east-1 \
     --cost-allocation-tags-status TagKey=app,Status=Active >/dev/null 2>&1; then
  echo "    'app' cost allocation tag is active (the budget and monthly report can see this app's costs)"
else
  echo "NOTE: couldn't activate the 'app' cost allocation tag yet; rerun ./deploy.sh tomorrow."
fi

say "Done!  $URL"
echo "    A new CloudFront distribution can take 5-10 minutes to answer everywhere."
alert_subscription_note() {
  # Remind only while the alert email's subscription still awaits confirmation (or can't be checked).
  [[ -n "${ALERT_EMAIL:-}" ]] || return 0
  local topic="arn:aws:sns:${REGION}:${ACCOUNT}:${STACK_NAME}-alerts" state
  state=$(aws sns list-subscriptions-by-topic --region "$REGION" --topic-arn "$topic" \
    --query "Subscriptions[?Protocol=='email' && Endpoint=='$ALERT_EMAIL'].SubscriptionArn | [0]" \
    --output text 2>/dev/null) || state=""
  case "$state" in
    arn:aws:sns:*) echo "    Alerts and invitation requests go to $ALERT_EMAIL (subscription confirmed)." ;;
    PendingConfirmation) echo "    Confirm the SNS subscription email sent to $ALERT_EMAIL to get alarms, invitation requests and the monthly report." ;;
    *) echo "    Couldn't check the alert subscription; if you haven't, confirm the SNS email sent to $ALERT_EMAIL." ;;
  esac
}
alert_subscription_note
echo "    Invite people with:  ./invite-user.sh someone@example.com"
