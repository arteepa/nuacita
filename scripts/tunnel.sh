#!/bin/sh
exec ssh -4 -N -o BatchMode=yes -o ConnectTimeout=10 -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o HostKeyAlias=piserver.local -o UserKnownHostsFile="$HOME/.ssh/piserver_known_hosts" -i "$HOME/.ssh/piserver_ed25519" -L 127.0.0.1:8087:127.0.0.1:8087 pablo@100.122.120.77
