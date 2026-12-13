#!/usr/bin/env bash
# Выполнять только в специально выделенной чистой копии packages.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1 GIT_TERMINAL_PROMPT=0
base=983a24a5a4c99d1626bbccf29dd86ab4cd804405
ci=$(realpath kit/noir-ci)
[[ -d packages/.git && ! -L packages && ! -e before.zip && -d logs ]]
(cd kit && sha256sum --strict -c noir-ci/SHA256SUMS)
cd packages
[[ $(git rev-parse HEAD) == "$base" && ! -e noir && ! -e output && ! -e packages/termux-tools/noir ]]
mapfile -t targets < <(awk '{print $2}' "$ci/after.sha256")
[[ ${#targets[@]} = 5 ]]
git diff --exit-code --quiet HEAD -- "${targets[@]}"
git diff --cached --quiet HEAD
if [[ ${GITHUB_ACTIONS:-} = true ]]; then
    [[ -z $(git status --porcelain --untracked-files=normal) ]]
fi
python3 -B - "$base" "${targets[@]}" <<'PY'
from pathlib import Path
import subprocess,sys,zipfile
base=sys.argv[1]
with zipfile.ZipFile('../before.zip','x',zipfile.ZIP_DEFLATED) as z:
    for name in sys.argv[2:]:
        data=subprocess.check_output(['git','cat-file','blob',base+':'+name])
        if Path(name).is_symlink() or Path(name).read_bytes()!=data:
            raise SystemExit('Изменён входной файл '+name)
        z.write(name,name)
with zipfile.ZipFile('../before.zip') as z:
    if z.testzip() or any(z.read(n)!=Path(n).read_bytes() for n in sys.argv[2:]):
        raise SystemExit('Ошибка проверки резервной копии')
PY
sha256sum ../before.zip
(
    cd "$ci/inputs"
    sha256sum --strict -c - <<'HASH'
77f951eb09eff84cc97c5e7e20cc5c48141aee5d794e098155925f9ba3de2cbd  NOIR_STAGE_2_CI.zip
1ae29b1b875d95cc626dae323b45a2ace759969862d96094b2fa6d13bffe20d2  termux-tools-v1.45.0.tar.gz
HASH
)
unzip -tq "$ci/inputs/NOIR_STAGE_2_CI.zip"
unzip -qn "$ci/inputs/NOIR_STAGE_2_CI.zip"
(cd noir && sha256sum --strict -c patches/SHA256SUMS)
cp "$ci/inputs/termux-tools-v1.45.0.tar.gz" noir/
python3 -B noir/tests/run_checks.py --archive "$PWD/noir/termux-tools-v1.45.0.tar.gz"
for p in noir/patches/0001-noir-package-name.patch noir/patches/0002-termux-tools.patch; do
    git apply --whitespace=nowarn --check "$p"
    git apply --whitespace=nowarn "$p"
done
sha256sum --strict -c - <<'HASH'
b98046c7fc46ed20ebd756b2a3e3201c916dfef2e16bc1eef8ad91de45001099  packages/termux-tools/build.sh
7ca90432f22b2a962e37404ff6ab6c8ed812312983bb1f5a681a45139cb6f154  scripts/properties.sh
3ed858d005cb32f26ca29e2c7d574f6bef2986c9e82fe3f0de56420692171241  packages/termux-tools/noir/termux-tools-v1.45.0.patch
HASH
git apply --check "$ci/0003-ci.patch"
git apply "$ci/0003-ci.patch"
sha256sum --strict -c "$ci/after.sha256"
git diff --check HEAD -- "${targets[@]}"
for f in "${targets[@]}" build-package.sh scripts/run-docker.sh; do bash -n "$f"; done
grep -Fx 'TERMUX_APP__PACKAGE_NAME="com.noir.terminal"' scripts/properties.sh
grep -Fx 'TERMUX_APP__NAMESPACE="com.termux"' scripts/properties.sh
grep -Fx 'TERMUX_PKG_REVISION=2' packages/termux-tools/build.sh
python3 -B "$ci/test_audit.py"
cp "$ci/container.sh" noir/
