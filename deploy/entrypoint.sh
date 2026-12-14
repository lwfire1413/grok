#!/bin/sh
set -eu

CONF="${CONF_PATH:-/config/pathline0.conf}"

if [ ! -f "$CONF" ]; then
  echo "missing $CONF — generate it with: pathline render-server --out pathline0.conf" >&2
  exit 1
fi

if [ ! -d /dev/net ]; then
  mkdir -p /dev/net
fi
if [ ! -e /dev/net/tun ]; then
  mknod /dev/net/tun c 10 200 || true
fi

sysctl -w net.ipv4.ip_forward=1 >/dev/null 2>&1 || true
sysctl -w net.ipv6.conf.all.forwarding=1 >/dev/null 2>&1 || true

wg-quick down pathline0 >/dev/null 2>&1 || true
wg-quick up "$CONF"

echo "Pathline data plane is up. UDP 51820 must be reachable on YOUR VPS public IP."
exec tail -f /dev/null
