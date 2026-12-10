#!/usr/bin/env bash
# hack/diskusage.sh — disk usage by directory
echo "=== disk / ==="
df -h / 2>/dev/null
echo "=== top dirs in ~ ==="
du -h --max-depth=2 "$HOME" 2>/dev/null | sort -rh | head -20 || echo "du not available"
