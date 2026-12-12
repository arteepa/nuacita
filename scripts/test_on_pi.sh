#!/bin/sh
# Isolated tests: no production data, secrets, audio devices or ports.
set -eu
cd "$(dirname "$0")/.."
test "$(pwd -P)" = /srv/apps/nuacita || { echo 'Ejecuta las pruebas en el Pi.' >&2; exit 1; }
exec sudo -n docker run --rm --init \
  --name nuacita-tests --memory 768m --cpus 2 --pids-limit 100 \
  --cap-drop ALL --security-opt no-new-privileges:true --read-only \
  --tmpfs /tmp:rw,size=256m,mode=1777 \
  -e NUA_DATA=/tmp/nuacita-test-data -e PYTHONDONTWRITEBYTECODE=1 \
  -e PYTHONPATH=/tmp/test-deps:/workspace \
  -v "$PWD/app:/workspace/app:ro" \
  -v "$PWD/tests:/workspace/tests:ro" \
  -v "$PWD/models:/workspace/models:ro" \
  -w /workspace nuacita:0.3.0 \
  sh -c 'python -m pip install --disable-pip-version-check --no-cache-dir --target /tmp/test-deps pytest==8.3.5 && python -m pytest -q -p no:cacheprovider'
