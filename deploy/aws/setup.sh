#!/usr/bin/env bash
# One-time on the instance (Ubuntu): compilers + cmake. Usage: bash deploy/aws/setup.sh
. "$(dirname "$0")/common.sh"
"${SSH[@]}" "sudo apt-get update -y && sudo apt-get install -y g++ cmake make tmux && mkdir -p ~/$REMOTE_DIR && nproc && free -h"
