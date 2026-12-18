#!/usr/bin/env bash
set -euo pipefail
kit=$(realpath "${1:?catalogue noir-proot}")
test "$(git rev-parse HEAD)" = 983a24a5a4c99d1626bbccf29dd86ab4cd804405
test -z "$(git status --porcelain)"
git apply --check "$kit/0001-noir-proot.patch"
git apply "$kit/0001-noir-proot.patch"
git diff --check
cp "$kit/proot-diagnostic.patch" packages/proot/noir-diagnostic.patch
cp "$kit/distro-prefix.patch" packages/proot-distro/noir-prefix.patch
grep -Fx 'TERMUX_APP__PACKAGE_NAME="com.noir.terminal"' scripts/properties.sh
grep -Fx 'TERMUX_APP__NAMESPACE="com.termux"' scripts/properties.sh
for recipe in packages/{libandroid-shmem,libtalloc,proot,proot-distro}/build.sh; do
    bash -n "$recipe"
done
test ! -e noir-proot-build.sh
cp "$kit/container.sh" noir-proot-build.sh
