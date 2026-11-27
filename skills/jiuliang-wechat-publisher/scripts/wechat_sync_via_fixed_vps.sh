#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 /abs/path/to/wechat-package [wechat_package_sync.py args...]" >&2
  echo "Example: $0 /abs/path/to/package --create-new" >&2
  exit 64
fi

PACKAGE_DIR="$1"
shift

VPS_HOST="${WECHAT_FIXED_VPS_HOST:?Set WECHAT_FIXED_VPS_HOST to your whitelisted fixed VPS host}"
VPS_USER="${WECHAT_FIXED_VPS_SSH_USER:-root}"
VPS_SSH_PORT="${WECHAT_FIXED_VPS_SSH_PORT:-22}"
SSH_KEY="${WECHAT_FIXED_VPS_SSH_KEY:-$HOME/.ssh/id_ed25519}"
SOCKS_PORT="${WECHAT_FIXED_SOCKS_PORT:-9910}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HELPER="${WECHAT_PACKAGE_SYNC_HELPER:-$SCRIPT_DIR/wechat_package_sync.py}"

if ! command -v proxychains4 >/dev/null 2>&1; then
  echo "Missing proxychains4. Install proxychains-ng or use an environment that already has it." >&2
  exit 69
fi

if lsof -nP -iTCP:"$SOCKS_PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Local SOCKS port $SOCKS_PORT is already in use. Set WECHAT_FIXED_SOCKS_PORT to another port." >&2
  exit 70
fi

CONF="$(mktemp)"
LOG="$(mktemp)"
SITE_DIR="$(mktemp -d)"
PID=""

cleanup() {
  if [[ -n "${PID}" ]]; then
    kill "$PID" 2>/dev/null || true
    wait "$PID" 2>/dev/null || true
  fi
  rm -f "$CONF" "$LOG"
  rm -rf "$SITE_DIR"
}
trap cleanup EXIT

cat >"$SITE_DIR/sitecustomize.py" <<'PY'
import urllib.request

urllib.request.getproxies = lambda: {}
urllib.request.getproxies_environment = lambda: {}
urllib.request.getproxies_macosx_sysconf = lambda: {}
PY

cat >"$CONF" <<EOF
strict_chain
proxy_dns
remote_dns_subnet 224
tcp_read_time_out 120000
tcp_connect_time_out 15000

[ProxyList]
socks5 127.0.0.1 $SOCKS_PORT
EOF

ssh -N \
  -D "127.0.0.1:$SOCKS_PORT" \
  -p "$VPS_SSH_PORT" \
  -i "$SSH_KEY" \
  -o BatchMode=yes \
  -o ExitOnForwardFailure=yes \
  -o ServerAliveInterval=30 \
  -o ServerAliveCountMax=2 \
  -o StrictHostKeyChecking=accept-new \
  "$VPS_USER@$VPS_HOST" >"$LOG" 2>&1 &
PID="$!"

TUNNEL_IP=""
for _ in {1..20}; do
  if ! kill -0 "$PID" 2>/dev/null; then
    cat "$LOG" >&2
    exit 71
  fi
  if command -v curl >/dev/null 2>&1; then
    TUNNEL_IP="$(curl -s --socks5-hostname "127.0.0.1:$SOCKS_PORT" --max-time 5 https://api.ipify.org || true)"
    if [[ -n "$TUNNEL_IP" ]]; then
      break
    fi
  fi
  sleep 0.5
done

if [[ -z "$TUNNEL_IP" ]]; then
  echo "Fixed WeChat sync tunnel did not become ready on 127.0.0.1:$SOCKS_PORT." >&2
  cat "$LOG" >&2
  exit 72
fi
echo "Fixed WeChat sync tunnel IP: $TUNNEL_IP"

env \
  -u HTTPS_PROXY -u HTTP_PROXY -u ALL_PROXY \
  -u https_proxy -u http_proxy -u all_proxy \
  NO_PROXY='*' no_proxy='*' \
  PYTHONPATH="$SITE_DIR${PYTHONPATH:+:$PYTHONPATH}" \
  proxychains4 -q -f "$CONF" \
  python3 "$HELPER" --package "$PACKAGE_DIR" "$@"
