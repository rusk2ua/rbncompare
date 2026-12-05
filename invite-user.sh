#!/usr/bin/env bash
# Invite someone to rbncompare. Cognito emails them a temporary password; they choose their own at first sign-in.
#   ./invite-user.sh someone@example.com          a regular user
#   ./invite-user.sh someone@example.com admin    also add them to the "admins" group
#   ./invite-user.sh someone@example.com resend   send the invitation again (expired temporary password)
set -euo pipefail
cd "$(dirname "$0")"
EMAIL="${1:?usage: ./invite-user.sh EMAIL [admin|resend]}"
REGION="${AWS_REGION:-us-east-2}"
STACK_NAME="${STACK_NAME:-rbncompare}"
POOL=$(aws cloudformation describe-stacks --region "$REGION" --stack-name "$STACK_NAME" \
  --query "Stacks[0].Outputs[?OutputKey=='UserPoolId'].OutputValue" --output text)
if [[ "${2:-}" == resend ]]; then
  aws cognito-idp admin-create-user --region "$REGION" --user-pool-id "$POOL" --username "$EMAIL" \
    --message-action RESEND --desired-delivery-mediums EMAIL >/dev/null
  echo "Invitation re-sent to $EMAIL"
  exit 0
fi
aws cognito-idp admin-create-user --region "$REGION" --user-pool-id "$POOL" --username "$EMAIL" \
  --user-attributes Name=email,Value="$EMAIL" Name=email_verified,Value=true \
  --desired-delivery-mediums EMAIL >/dev/null
echo "Invited $EMAIL"
if [[ "${2:-}" == admin ]]; then
  aws cognito-idp admin-add-user-to-group --region "$REGION" --user-pool-id "$POOL" --username "$EMAIL" \
    --group-name admins
  echo "Added $EMAIL to admins"
fi
