#!/usr/bin/env bash
# hack/listproc.sh — top processes by CPU/memory
echo "=== top processes ==="
ps aux --sort=-%cpu 2>/dev/null | head -15 || ps aux | head -15
