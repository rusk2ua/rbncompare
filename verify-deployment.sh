#!/usr/bin/env bash
# Smoke-test a deployed rbncompare: site, config, security headers, and that the API refuses unsigned requests.
#   ./verify-deployment.sh [https://rbncompare.microwavedx.com]
set -uo pipefail
URL="${1:-https://rbncompare.microwavedx.com}"
ok=0; bad=0
check() { if eval "$2"; then echo "PASS  $1"; ok=$((ok+1)); else echo "FAIL  $1"; bad=$((bad+1)); fi; }
check "home page loads"            "curl -fsS '$URL/' | grep -q 'rbncompare'"
check "config.js has a client id"  "curl -fsS '$URL/config.js' | grep -q 'clientId: \"[a-z0-9]'"
check "app.js loads"               "curl -fsS -o /dev/null '$URL/app.js'"
check "CSP header present"         "curl -fsSI '$URL/' | grep -qi 'content-security-policy'"
check "API refuses no token (401)" "[[ \$(curl -s -o /dev/null -w '%{http_code}' '$URL/api/me') == 401 ]]"
echo "$ok passed, $bad failed"
[[ $bad -eq 0 ]]
