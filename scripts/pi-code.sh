#!/bin/sh
# Open or reattach to the persistent Codex session on the Pi.
exec ssh -4 -t \
  -o BatchMode=yes -o ConnectTimeout=10 \
  -o ServerAliveInterval=30 -o ServerAliveCountMax=3 \
  -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes \
  -o HostKeyAlias=piserver.local \
  -o UserKnownHostsFile="$HOME/.ssh/piserver_known_hosts" \
  -i "$HOME/.ssh/piserver_ed25519" pablo@100.122.120.77 \
  'export PATH="$HOME/.local/bin:$PATH"; exec tmux new-session -A -s nuacita -c /srv/apps/nuacita "codex"'
