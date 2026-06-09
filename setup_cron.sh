#!/bin/bash
# Install 3x daily cron jobs for the customer discovery pipeline.
# Runs at 08:00, 13:00, and 20:00 local time.
# Safe to re-run — existing entries are removed first.

set -e
PYTHON="$HOME/opt/anaconda3/bin/python"
RUNNER="$HOME/customer-discovery/cron_runner.py"
LOG="$HOME/customer-discovery/cron.log"

# Verify python exists
if [ ! -f "$PYTHON" ]; then
  echo "ERROR: $PYTHON not found. Update PYTHON= in this script."
  exit 1
fi

# Remove any existing customer-discovery cron lines
EXISTING=$(crontab -l 2>/dev/null | grep -v "customer-discovery/cron_runner" || true)

# Add three new entries
NEW_CRON=$(cat << EOF
$EXISTING
# Customer Discovery Pipeline — 3x daily (find + score)
0  8 * * * cd $HOME/customer-discovery && $PYTHON $RUNNER >> $LOG 2>&1
0 13 * * * cd $HOME/customer-discovery && $PYTHON $RUNNER >> $LOG 2>&1
0 20 * * * cd $HOME/customer-discovery && $PYTHON $RUNNER >> $LOG 2>&1
EOF
)

echo "$NEW_CRON" | crontab -
echo "Crontab updated. Current entries:"
crontab -l | grep -E "customer-discovery|^#.*Customer"
