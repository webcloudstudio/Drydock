#!/usr/bin/env bash
set -euo pipefail

repo_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd -- "$repo_dir"

drydock publish docs/Drydock_Specification.md --output docs/index.html --flatten --theme sail
drydock publish docs/Drydock_Specification.md --output docs/Drydock_Specification.html --theme sail --pdf --pdf-output docs/Drydock_Specification.pdf
