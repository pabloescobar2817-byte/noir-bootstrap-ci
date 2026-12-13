#!/usr/bin/env bash
# Аргументы передаёт только изолированный runner.
set -euo pipefail
cd /home/builder/termux-packages
[[ ${CI:-} = true && $(id -un) = builder && $(uname -m) = x86_64 ]]
sha256sum --strict -c - <<'HASH'
1ae29b1b875d95cc626dae323b45a2ace759969862d96094b2fa6d13bffe20d2  noir/termux-tools-v1.45.0.tar.gz
04c9a575272eb5a5582be1fd151f2e1a642899f1831bbb4ddcfbf39371ed21ec  noir/tests/check_paths.py
3ed858d005cb32f26ca29e2c7d574f6bef2986c9e82fe3f0de56420692171241  packages/termux-tools/noir/termux-tools-v1.45.0.patch
HASH
case "$1" in
    tools)
        mkdir output
        [[ -w output ]]
        ./build-package.sh -C -a aarch64 termux-tools
        test -s output/noir-tools.Makefile
        ;;
    bootstrap)
        [[ ! -e output/bootstrap-aarch64.zip ]]
        echo 'a9affc52c9596ee0682bcdd4ceb3c0b235eb221d83d733dfd9b0dff45897cb0d  noir/nano-9.3.tar.xz' | sha256sum --strict -c -
        mkdir -p "$HOME/.termux-build/nano/cache"
        cp noir/nano-9.3.tar.xz "$HOME/.termux-build/nano/cache/"
        ./scripts/build-bootstraps.sh --architectures aarch64
        test -s output/bootstrap-aarch64.zip
        ;;
    *) exit 2 ;;
esac
