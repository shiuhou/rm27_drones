#!/usr/bin/env bash
# Historical T8–T13 synthetic matrix, including its original 112° scale fixture.
# Run from the parent RM27 checkout. Workstation only. Uses an existing T7.1 cache.
set -euo pipefail
X="$(realpath "${1:?absolute lab artifacts root}")"
P="${P:-python3}"
T="$PWD/components/rm27_tracking_rk3576"
L="rm27/experiments/vision_lab"
B="$T/detector/tools/video_replay"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD:$PWD/components/rm27_sim:$T/src:$B"
run="$X/frozen"
rgb="$X/rgb/dart_rgb_stream"
binary="$X/observed1/observed"
lab() {
    local task="$1"
    shift
    timeout 300 "$P" -m "rm27.experiments.vision_lab.$task" "$@"
}
fixture() {
    local root="$1" out="$1/$2"
    shift 2
    lab replay "$root/inputs" "$out" "$binary" "$rgb" --live --board-method aligned "$@"
    lab estimate "$root/inputs" "$out" "$out/result" --delay recorded
    lab evaluate "$root" "$out" "$out/result"
}
seeds=(73 109 157)
case "${2:-matrix}" in
    matrix)
        mkdir "$run"
        sha256sum "$L"/{acquire,blind,board,estimate,evaluate,green,native,optics,replay,scale,scene,shared}.py \
            "$L/validate.sh" rm27/perception/fixed_reference.py "$T"/src/rm27_tracking/{geometry,flow,rgb_protocol,rectification}.py "$T"/src/rm27_tracking/detectors/*.py \
            "$T"/detector/main/include/dart/{pixel_tracker,pixel_marker,chroma_marker}.hpp \
            "$T"/src/rm27_tracking/{shared,runtime,pipeline}.py \
            "$B"/{benchmark_openvins,benchmark_rk3576,benchmark_shared}.py \
            "$B"/openvins_probe/{probe.cpp,visual_support.hpp,observed.py} "$B"/rgb_stream.cpp \
            components/rm27_vio/rm27/perception/vision/localization/state_output.py \
            "$rgb" "$binary" > "$run/sources.sha256"
        lab green "$run/green" "$rgb" --seeds "${seeds[@]}"
        lab board "$run/board" --seeds "${seeds[@]}" --methods geometry features quad aligned margin
        lab scale "$run/raw" --optics legacy112 --seeds "${seeds[@]}"
        lab scale "$run/fitted" --optics legacy112 --seeds "${seeds[@]}" --refine
        for seed in "${seeds[@]}"; do
            for rig in wide reference; do
                for fps in 20 30; do
                    for case in degraded clear; do
                        root="$run/$seed-$rig-$fps-$case"
                        flags=(--seed "$seed" --fps "$fps")
                        if [[ "$rig" == wide ]]; then flags+=(--near-field --wide --side .08); fi
                        if [[ "$case" == degraded ]]; then flags+=(--degraded); fi
                        lab acquire "$root" "${flags[@]}"
                        fixture "$root" candidate --skip-bad
                        if [[ "$case" == degraded ]]; then
                            fixture "$root" baseline
                        else
                            lab blind "$root" "$root/candidate" "$root/blind"
                        fi
                    done
                done
            done
        done
        ;;
    paced)
        sha256sum --check --quiet "$run/sources.sha256"
        mkdir "$run/paced"
        for fps in 20 30; do
            root="$run/73-wide-$fps-degraded"
            for j in 1 2 3 4; do
                out="$run/paced/$fps-$j"
                flags=()
                if [[ $j == 2 || $j == 3 ]]; then flags=(--with-tags); fi
                lab shared "$root/inputs" "$out" "$binary" "$rgb" --compare "$root/candidate" \
                    --skip-bad --board-method aligned "${flags[@]}"
                lab estimate "$root/inputs" "$out" "$out/result" --delay measured
                lab evaluate "$root" "$out" "$out/result"
            done
        done
        ;;
    *) exit 2;;
esac
sha256sum --check --quiet "$run/sources.sha256"
