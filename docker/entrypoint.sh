#!/bin/sh
# Installs the bind-mounted source tree in editable mode so photobooth-app discovers the plugin through its
# real entry point, then runs the requested command. Nothing is written into the source tree.
set -e
if [ -f /workspace/pyproject.toml ]; then
  pip install --quiet --no-deps --no-build-isolation --editable /workspace
fi
exec "$@"
