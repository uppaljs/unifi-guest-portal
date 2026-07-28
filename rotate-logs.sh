#!/bin/sh
# Log-maintenance loop for the sidecar container.
#  1. Rotate nginx logs daily (logrotate + copytruncate).
#  2. Gzip rotated archives older than 7 days — both nginx and the Python-rotated
#     portal-/unifi- app logs. Active *.log files and recent archives stay plain.
set -e

apk add --no-cache logrotate >/dev/null 2>&1 || true

while true; do
    logrotate -s /logs/.logrotate.state /etc/logrotate.d/nginx || true

    find /logs -maxdepth 1 -type f \
        \( -name 'nginx-*.log-*' -o -name 'portal-*.log' -o -name 'unifi-*.log' \) \
        ! -name '*.gz' -mtime +7 -exec gzip {} + || true

    sleep 3600
done
