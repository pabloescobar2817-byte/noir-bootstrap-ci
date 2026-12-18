#!/usr/bin/env bash
# Keep failed build products outside the verified path, even if collection failed.
set -euo pipefail
shopt -s nullglob
src=${1:?builder output}
dest=${2:?new quarantine directory}
mkdir "$dest"
printf '%s\n' 'UNVERIFIED - DO NOT INSTALL' 'ПРОВЕРКА НЕ ПРОЙДЕНА. УСТАНОВКА ЗАПРЕЩЕНА.' \
    'Checksums here are for diagnostics and transport only.' > "$dest/DO_NOT_INSTALL.txt"
count=0
for deb in "$src"/*.deb; do
    [[ -f $deb && ! -L $deb ]] || continue
    name=${deb##*/}
    if [[ ! $name =~ ^[a-zA-Z0-9+._:~-]+$ ]]; then
        name="unknown-$count.deb"
    fi
    cp -- "$deb" "$dest/$name.UNVERIFIED"
    count=$((count + 1))
done
if (( count > 0 )); then
    (cd "$dest" && sha256sum -- *.UNVERIFIED > TRANSPORT_SHA256SUMS)
fi
printf 'UNVERIFIED - DO NOT INSTALL: %s files\n' "$count"
