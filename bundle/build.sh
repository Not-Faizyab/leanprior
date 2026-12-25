#!/bin/sh
# Packs leanprior.mcpb, a one-file install for Claude Desktop and other MCP clients.
set -eu
cd "$(dirname "$0")/.."
root=$(pwd); tmp=$(mktemp -d)
mkdir "$tmp/server"
cp leanprior.py "$tmp/server/"; cp LICENSE PRIVACY.md bundle/manifest.json bundle/icon.png "$tmp/"
rm -f leanprior.mcpb; (cd "$tmp" && zip -q -X -r "$root/leanprior.mcpb" .); rm -r "$tmp"
