#!/usr/bin/env bash
set -eu
bash "$(dirname "${BASH_SOURCE[0]}")/../common/empty-projects.sh"
cat > "$HOME/work/search-index/CLAUDE.md" <<'END'
# search-index

Rebuild: python3 reindex.py --all
END
