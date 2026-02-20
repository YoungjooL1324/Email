#!/bin/bash
# Installs a cron job that runs bloomberg_summarizer.py every day at 10:00pm.
# Run this once after completing the Gmail OAuth flow.

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="$(command -v python3)"
SCRIPT="$SCRIPT_DIR/bloomberg_summarizer.py"
LOG="$SCRIPT_DIR/logs/cron.log"

if [ ! -f "$SCRIPT" ]; then
    echo "Error: $SCRIPT not found."
    exit 1
fi

if [ ! -f "$SCRIPT_DIR/token.json" ]; then
    echo "Error: token.json not found."
    echo "Run 'python3 bloomberg_summarizer.py' first to complete the Gmail OAuth flow."
    exit 1
fi

mkdir -p "$SCRIPT_DIR/logs"

CRON_LINE="0 22 * * * $PYTHON $SCRIPT >> $LOG 2>&1"

# Remove any existing entry for this script, then add the new one
(crontab -l 2>/dev/null | grep -v "bloomberg_summarizer.py"; echo "$CRON_LINE") | crontab -

echo "Cron job installed:"
echo "  $CRON_LINE"
echo ""
echo "The summarizer will run every day at 10:00pm."
echo "Logs will be written to: $LOG"
echo "Summaries will be saved to: $SCRIPT_DIR/summaries/"
