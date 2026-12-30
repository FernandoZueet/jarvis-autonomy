#!/bin/sh
set -eu
umask 077
# The Supervisor may mount /data owned by root. Prepare only our own directory.
install -d -m 0700 -o jarvis -g jarvis "${JARVIS_DATA_DIR}"
exec gosu jarvis "$@"
