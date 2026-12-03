#!/usr/bin/env bash
# Converts OpenAI's original Whisper weights into the CTranslate2 int8 format
# that faster-whisper loads. Runs in a throwaway python container, so torch and
# transformers (several GB) never get installed on the host.
#
# Usage: convert-model.sh <models-dir>
#   e.g. sudo ./convert-model.sh /opt/stacks/whisper/models
#
# Result: <models-dir>/whisper-large-v3-turbo-ct2/ (model.bin ~0.8 GB, config,
# tokenizer.json, preprocessor_config.json, SOURCE.txt). Ansible runs this for
# you when model.bin is missing; you only need it by hand to convert elsewhere.
#
# Disk: about 5 GB at peak, all temporary except the 0.8 GB result. The 1.6 GB
# download is cached in <models-dir>/.hf-cache (deleted at the end); torch and
# the rest (~2 GB) live in the throwaway container under Docker's data root.
set -euo pipefail

MODELS_DIR="${1:?Usage: $0 <models-dir>}"
# Weights come straight from OpenAI's own Hugging Face repo, pinned to a commit
# so a changed upstream can't silently change what you run.
SOURCE_MODEL="${SOURCE_MODEL:-openai/whisper-large-v3-turbo}"
SOURCE_REVISION="${SOURCE_REVISION:-41f01f3fe87f28c78e2fbf8b568835947dd65ed9}"
OUTPUT_NAME="${OUTPUT_NAME:-whisper-large-v3-turbo-ct2}"
# Converter toolchain. ctranslate2 and transformers are pinned. torch comes from
# PyTorch's CPU-only index (much smaller than the default CUDA build); it only
# loads the weights, so its exact version is recorded rather than pinned.
CT2_VERSION="${CT2_VERSION:-4.9.1}"
TRANSFORMERS_VERSION="${TRANSFORMERS_VERSION:-5.25.1}"

if [ -f "$MODELS_DIR/$OUTPUT_NAME/model.bin" ]; then
  echo "$MODELS_DIR/$OUTPUT_NAME already exists; delete it to convert again."
  exit 0
fi
mkdir -p "$MODELS_DIR"
# Convert into a temporary folder and rename at the end, so a failed or
# interrupted run never leaves a half-written model that looks finished.
rm -rf "${MODELS_DIR:?}/.tmp-$OUTPUT_NAME" "${MODELS_DIR:?}/.hf-cache"

docker run --rm \
  -v "$(cd "$MODELS_DIR" && pwd):/models" \
  -e HF_HOME=/models/.hf-cache \
  -e SOURCE_MODEL="$SOURCE_MODEL" -e SOURCE_REVISION="$SOURCE_REVISION" -e OUTPUT_NAME="$OUTPUT_NAME" \
  -e CT2_VERSION="$CT2_VERSION" -e TRANSFORMERS_VERSION="$TRANSFORMERS_VERSION" \
  python:3.13-slim sh -euc '
    pip install --no-cache-dir --quiet --root-user-action=ignore \
      --index-url https://download.pytorch.org/whl/cpu torch
    pip install --no-cache-dir --quiet --root-user-action=ignore \
      "ctranslate2==$CT2_VERSION" "transformers==$TRANSFORMERS_VERSION"
    tmp="/models/.tmp-$OUTPUT_NAME"
    ct2-transformers-converter \
      --model "$SOURCE_MODEL" --revision "$SOURCE_REVISION" \
      --output_dir "$tmp" \
      --copy_files tokenizer.json preprocessor_config.json \
      --quantization int8
    printf "source: %s\nrevision: %s\nconverter: ctranslate2==%s transformers==%s torch==%s\nquantization: int8\nconverted: %s\n" \
      "$SOURCE_MODEL" "$SOURCE_REVISION" "$CT2_VERSION" "$TRANSFORMERS_VERSION" \
      "$(python -c "import torch; print(torch.__version__)")" "$(date -u +%FT%TZ)" \
      > "$tmp/SOURCE.txt"
    mv "$tmp" "/models/$OUTPUT_NAME"
    rm -rf /models/.hf-cache
  '
echo "Done: $MODELS_DIR/$OUTPUT_NAME"
ls -lh "$MODELS_DIR/$OUTPUT_NAME"
