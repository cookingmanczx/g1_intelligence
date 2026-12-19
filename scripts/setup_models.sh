#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p models
exec 8>models/.install.lock
flock 8
case "${1:-help}" in
  asr-small|asr-large)
    id=vosk-model-small-cn-0.22
    [[ "$1" != asr-large ]] || id=vosk-model-cn-0.22
    [[ ! -s "models/$id/am/final.mdl" ]] || exit 0
    src="https://alphacephei.com/vosk/models/$id.zip"
    archive="models/$id.zip"
    if [[ ! -f "$archive" ]]; then
      curl -fL --retry 4 -C - -o "$archive.part" "$src"
      mv "$archive.part" "$archive"
    fi
    if [[ -n ${MODEL_SHA256:-} ]]; then echo "$MODEL_SHA256  $archive" | sha256sum -c -; fi
    tmp=$(mktemp -d models/.extract.XXXXXX)
    trap 'rm -rf "$tmp"' EXIT
    unzip -q "$archive" -d "$tmp"
    test -s "$tmp/$id/am/final.mdl"
    [[ ! -e "models/$id" ]] || { echo "Incomplete destination exists" >&2; exit 1; }
    mv "$tmp/$id" models/
    sha256sum "$archive" > "models/$id.sha256"
    ;;
  face)
    for spec in "yunet face_detection_yunet face_detection_yunet_2023mar.onnx" "sface face_recognition_sface face_recognition_sface_2021dec.onnx"; do
      read -r dest dir name <<< "$spec"
      [[ ! -s "models/$dest.onnx" ]] || continue
      curl -fL --retry 4 -C - -o "models/$dest.part" "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/$dir/$name"
      test "$(wc -c < "models/$dest.part")" -gt 100000
      mv "models/$dest.part" "models/$dest.onnx"
      sha256sum "models/$dest.onnx"
    done;;
  *) echo "Select asr-small | asr-large | face. Offline: copy the same files into models/.";;
esac
