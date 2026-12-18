#!/usr/bin/env bash
set -euo pipefail
kit=$(dirname "$(realpath "$0")")
bash "$kit/collect.sh" output verified
python3 -B -u "$kit/audit.py" verified
(cd verified && sha256sum --strict -c SHA256SUMS)
