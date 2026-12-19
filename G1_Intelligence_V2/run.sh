#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mode=${1:-check}; shift || true
case "$mode" in
 check) .venv/bin/python -m unittest discover -s G1_Intelligence_V2 -p 'test_*.py' -v ;;
 media) exec .venv/bin/python G1_Intelligence_V2/media.py "$@" ;;
 business) exec .venv/bin/python G1_Intelligence_V2/business.py "$@" ;;
 ros-image) exec /usr/bin/python3 G1_Intelligence_V2/ros_image.py "$@" ;;
 *) echo 'check | media devices/camera/record/play/wav/asr | business status/task/intent | ros-image';exit 2;;
esac
