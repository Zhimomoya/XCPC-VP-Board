#!/bin/sh
set -eu
xcpc_submit_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
for xcpc_submit_python in python3 python; do
  if command -v "$xcpc_submit_python" >/dev/null 2>&1 &&
     "$xcpc_submit_python" -c 'import sys; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1; then
    exec "$xcpc_submit_python" "$xcpc_submit_dir/install-submit.py" "$@"
  fi
done
printf '%s\n' 'Python 3.10 or newer is required. Install Python, then run this installer again.' >&2
exit 1
