#!/usr/bin/env bash
set -euo pipefail
cd /home/builder/termux-packages
test "${CI:-}" = true
test "$(id -un)" = builder
test "$(uname -m)" = x86_64
mkdir output
# Build the native dependency closure with the original Termux build scripts.
./build-package.sh -a aarch64 libandroid-shmem libtalloc proot
# The distro package only copies audited pure Python source. Its declared
# runtime Python dependency is supplied by NOIR, not by the build container.
./build-package.sh -s -a aarch64 proot-distro
