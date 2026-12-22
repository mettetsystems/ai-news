#!/usr/bin/env bash
set -euo pipefail

ROOT="/home/ojoseph/ai-news"
PYTHON="$(command -v python3)"
LOG_DIR="$ROOT/logs"
mkdir -p "$LOG_DIR"

UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$UNIT_DIR"

cat > "$UNIT_DIR/ai-news-update.service" <<EOF
[Unit]
Description=Update AI News Desk from YouTube channel descriptions

[Service]
Type=oneshot
WorkingDirectory=$ROOT
ExecStart=$PYTHON $ROOT/scripts/update_site.py
StandardOutput=append:$LOG_DIR/update.log
StandardError=append:$LOG_DIR/update.log
EOF

cat > "$UNIT_DIR/ai-news-update.timer" <<EOF
[Unit]
Description=Run the AI News Desk update every 24 hours

[Timer]
OnCalendar=*-*-* 06:00:00
Persistent=true
Unit=ai-news-update.service

[Install]
WantedBy=timers.target
EOF

if command -v systemctl >/dev/null 2>&1 && systemctl --user daemon-reload >/dev/null 2>&1; then
  systemctl --user enable --now ai-news-update.timer
  systemctl --user list-timers ai-news-update.timer --no-pager || true
  echo "Installed systemd user timer ai-news-update.timer"
  exit 0
fi

CRON_LINE="0 6 * * * $PYTHON $ROOT/scripts/update_site.py >> $LOG_DIR/update.log 2>&1"
(crontab -l 2>/dev/null | grep -v "ai-news/scripts/update_site.py" || true; echo "$CRON_LINE") | crontab -
echo "Installed daily cron update"
crontab -l
