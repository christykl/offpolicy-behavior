#!/bin/bash
# launch.sh pilot | launch.sh score BATCH | launch.sh generate BATCH
set -euo pipefail
cd "$(dirname "$0")/../.."
stage="${1:?Give a stage: pilot, score or generate}"
args=(--stage "$stage")
if [ "$stage" != pilot ]; then args+=(--batch "${2:?Give the batch ID of the finished pilot}"); fi
mkdir -p results/step5
uvx --python 3.12 'modal<1.7' run --detach experiments/step5/modal_step5.py::launch "${args[@]}" 2>&1 | tee "results/step5/launch-$stage-$(date +%Y%m%d-%H%M%S).log"
