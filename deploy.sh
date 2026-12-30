#!/usr/bin/env bash
# Build FABL Product Lab and publish it to both branches:
#   main      -> source (content/, assets/, build.py, docs/)
#   gh-pages  -> the built site at branch root (GitHub Pages publishing source)
#
# Usage: ./deploy.sh "post: 002-product-name"
# Never force-pushes.
set -euo pipefail
cd "$(dirname "$0")"

MSG="${1:-deploy: update site}"

# 0) start from the latest main when the remote already has one
if git rev-parse --verify -q origin/main >/dev/null 2>&1; then
  git pull -q --rebase --autostash origin main
fi

python3 build.py

# 1) main branch
git add -A
if ! git diff --cached --quiet; then
  git commit -q -m "$MSG"
fi
git push -q origin main
echo "✓ pushed main"

# 2) gh-pages branch — commit the docs/ tree as the branch root (no worktree needed)
TREE="$(git rev-parse main:docs)"
OLD="$(git rev-parse -q --verify refs/remotes/origin/gh-pages 2>/dev/null || true)"
if [ -n "$OLD" ] && [ "$(git rev-parse "$OLD^{tree}")" = "$TREE" ]; then
  echo "✓ gh-pages already up to date"
  exit 0
fi

if [ -n "$OLD" ]; then
  COMMIT="$(git commit-tree "$TREE" -p "$OLD" -m "$MSG")"
else
  COMMIT="$(git commit-tree "$TREE" -m "$MSG")"
fi
git push -q origin "$COMMIT:refs/heads/gh-pages"
echo "✓ pushed gh-pages ($COMMIT)"
