#!/usr/bin/env bash
# The invented projects in ~/work that the sessions run in, and an empty history for tendr and tmux to write to.
set -eu
for project in notes payments-api payments-api-prod docs-site mobile-app search-index weather-bot scratch; do
  mkdir -p "$HOME/work/$project"
  echo "# $project" > "$HOME/work/$project/README.md"
done
cat > "$HOME/work/docs-site/README.md" <<'END'
# docs-site

## Install

    npm install
    npm run dev
END
echo "Write in short sentences." > "$HOME/work/docs-site/CLAUDE.md"
mkdir -p "$HOME/cwd/.tendr"
touch "$HOME/cwd/.tendr/history"
