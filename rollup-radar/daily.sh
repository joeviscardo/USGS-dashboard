#!/usr/bin/env bash
# One scheduled run of the radar, for a machine that starts empty each day.
#
# The running sheet lives in state/radar.sql (a plain SQL dump, committed to
# git), so this script:
#   1. rebuilds the database from state/radar.sql,
#   2. scans every unscanned list from the last four days, enriches, scores,
#      and re-checks older finds against EDGAR,
#   3. writes state/summary.md (what's new), state/report.html and
#      state/radar_sheet.csv, saves state/radar.sql,
#   4. stages those files. Committing and pushing is left to the caller.
#
# Usage: RADAR_CONTACT="Your Name you@example.com" bash rollup-radar/daily.sh
set -euo pipefail

cd "$(dirname "$0")"
mkdir -p state

python3 radar.py --out state --state state/radar.sql run "$@"

git add state/radar.sql state/radar_sheet.csv state/report.html state/summary.md
if git diff --cached --quiet -- state; then
  echo "daily.sh: state unchanged."
else
  echo "daily.sh: state updated and staged:"
  git diff --cached --stat -- state
fi
