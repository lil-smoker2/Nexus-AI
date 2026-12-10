#!/usr/bin/env bash
# hack/sysinfo.sh — quick system summary
echo "=== uname ==="
uname -a
echo "=== uptime ==="
uptime
echo "=== cpu ==="
nproc
echo "=== memory ==="
free -h 2>/dev/null || cat /proc/meminfo | head -5
echo "=== disk ==="
df -h / 2>/dev/null
echo "=== users ==="
who
