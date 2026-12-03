#!/usr/bin/env bash
set -euo pipefail

repo_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd -- "$repo_dir/docs/posts"

for post in claudecode claudeworkflows 20261029.codex; do
    echo "$post"
    drydock publish "$post.md" --output "$post.html" --theme slate
done
