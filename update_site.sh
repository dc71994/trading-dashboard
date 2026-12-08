#!/bin/bash
set -euo pipefail

# Navigate to the project directory
cd "$(dirname "$0")"

echo "🔄 Running RS System Scanner..."
python3 -m rs_system.main

echo "📦 Committing changes to Git..."
git add .
if ! git diff --cached --quiet; then
    git commit -m "Automated update: $(date '+%Y-%m-%d %H:%M:%S')"
else
    echo "ℹ️  No repository changes to commit."
fi

echo "🚀 Pushing to GitHub..."
if git push origin main; then
    echo "✅ Deployment complete! Your website will update in a minute or two."
else
    echo "❌ git push failed (check your GitHub credentials/token). Local build in docs/index.html is up to date."
    exit 1
fi
