#!/usr/bin/env bash
# Keep the runtime closure. Exclude only the two known development archives.
set -euo pipefail
shopt -s nullglob
src=${1:?input directory}
dest=${2:?new output directory}
mkdir "$dest"
for deb in "$src"/*.deb; do
    [[ -f $deb && ! -L $deb ]] || exit 1
    package=$(dpkg-deb -f "$deb" Package)
    case "$package" in
        libandroid-shmem|libtalloc|proot|proot-distro)
            cp -- "$deb" "$dest/"
            ;;
        libandroid-shmem-static|libtalloc-static)
            printf 'Excluded development package %s\n' "$package"
            ;;
        *)
            printf 'Unexpected package from builder: %q\n' "$package" >&2
            exit 1
            ;;
    esac
done
