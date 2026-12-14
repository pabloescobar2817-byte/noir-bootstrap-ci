#!/usr/bin/env bash
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
phase=${1:?phase}
case "$phase" in prepare|tools|deb|bootstrap|verify) ;; *) exit 2 ;; esac
ci=$(realpath kit/noir-ci)
logs=$(realpath logs)
[[ ! -e "$logs/$phase.log" ]]
log=$logs/$phase.log
date -u > "$log"
trap 'rc=$?; echo "phase=$phase exit=$rc time=$(date -u +%FT%TZ)" >> "$log"' EXIT
if [[ $phase = prepare ]]; then
    bash "$ci/prepare.sh" 2>&1 | tee -a "$log"
    cp "$ci/SHA256SUMS" "$logs/kit.sha256"
    git -C packages rev-parse HEAD > "$logs/base.txt"
    exit 0
fi
# Никакого локального запуска тяжёлых этапов.
[[ ${GITHUB_ACTIONS:-} = true && ${GITHUB_EVENT_NAME:-} = workflow_dispatch ]]
[[ ${RUNNER_ENVIRONMENT:-} = github-hosted && ${RUNNER_OS:-} = Linux && ${RUNNER_ARCH:-} = X64 ]]
[[ $PWD = "$GITHUB_WORKSPACE" && -f "$logs/base.txt" ]]
cd packages
sha256sum --strict -c "$ci/after.sha256" >> "$log"
cmp noir/container.sh "$ci/container.sh"
(cd noir && sha256sum --strict -c patches/SHA256SUMS) >> "$log"
case "$phase" in
    tools|bootstrap)
        export CONTAINER_NAME="noir-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"
        if [[ $phase = tools ]]; then
            [[ ! -e output && ! -e ../candidate ]]
            if docker container inspect "$CONTAINER_NAME" >/dev/null 2>&1; then exit 1; fi
            echo "$(($(date +%s) + 310 * 60))" > "$logs/deadline.txt"
            df -h . | tee -a "$log"
            timeout 15m docker pull ghcr.io/termux/package-builder:latest
            docker image inspect --format '{{index .RepoDigests 0}}' ghcr.io/termux/package-builder:latest > "$logs/image.txt"
            printf '%s\n' "$GITHUB_SHA" > "$logs/kit-commit.txt"
        else
            sha256sum --strict -c "$logs/termux-tools.sha256" >> "$log"
            docker container inspect "$CONTAINER_NAME" >/dev/null
            curl -fsSL --proto '=https' --retry 3 --connect-timeout 15 --max-time 120 \
                https://ftp.gnu.org/gnu/nano/nano-9.3.tar.xz -o noir/nano-9.3.tar.xz
            echo 'a9affc52c9596ee0682bcdd4ceb3c0b235eb221d83d733dfd9b0dff45897cb0d  noir/nano-9.3.tar.xz' | sha256sum --strict -c - >> "$log"
        fi
        TERMUX_BUILDER_IMAGE_NAME=$(<"$logs/image.txt")
        [[ $TERMUX_BUILDER_IMAGE_NAME =~ ^ghcr.io/termux/package-builder@sha256:[0-9a-f]{64}$ ]]
        export TERMUX_BUILDER_IMAGE_NAME
        remaining=$(( $(<"$logs/deadline.txt") - $(date +%s) ))
        (( remaining > 0 ))
        # Полный вывод доступен в консоли Actions. В артефакт идут только события сборки.
        timeout --kill-after=60s "$remaining" ./scripts/run-docker.sh bash \
            /home/builder/termux-packages/noir/container.sh "$phase" 2>&1 |
            awk -v journal_file="$log" '{
                print; fflush()
                if ($0 ~ /^\[\*\] (Building |Extracting |Creating |Finished successfully )/ ||
                    $0 ~ /^Failed to build package / || $0 ~ /^termux - building / ||
                    $0 ~ /^termux - finished building / || $0 ~ /^Processing package /) {
                    if ($0 !~ /[\/@:=%]/ && length($0)<220) {
                        print strftime("%FT%TZ",systime(),1), $0 >> journal_file; fflush(journal_file)
                    }
                }
            }'
        df -h . | tee -a "$log"
        ;;
    deb)
        python3 -B "$ci/audit.py" deb 2>&1 | tee -a "$log"
        ;;
    verify)
        zip=output/bootstrap-aarch64.zip
        test -s "$zip"
        unzip -tq "$zip" 2>&1 | tee -a "$log"
        python3 -B "$ci/audit.py" verify 2>&1 | tee -a "$log"
        mkdir ../candidate
        cp "$zip" ../candidate/bootstrap-aarch64.zip
        cmp "$zip" ../candidate/bootstrap-aarch64.zip
        cd ../candidate
        sha256sum bootstrap-aarch64.zip > SHA256SUMS
        sha256sum --strict -c SHA256SUMS
        cp SHA256SUMS "$logs/bootstrap.sha256"
        ;;
esac
