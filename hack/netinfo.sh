#!/usr/bin/env bash
# hack/netinfo.sh — network interfaces and listening ports
echo "=== interfaces ==="
ip addr 2>/dev/null || ifconfig 2>/dev/null
echo "=== listening ports ==="
ss -tlnp 2>/dev/null || netstat -tlnp 2>/dev/null
