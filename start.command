#!/bin/zsh
# Double-click in Finder: starts the repo monitor and opens it in the browser
# (or just opens it, if it is already running).
cd "$(dirname "$0")"
exec python3 server.py
