#!/usr/bin/env bash
# Source me (Git Bash / Linux / macOS; bash or zsh):   source scripts/env.sh
# Puts the portable toolchain from .tools/ (see scripts/setup-tools.sh) first on PATH.
# Without .tools/ it changes nothing beyond SPICERUSH_ROOT / SPICERUSH_TOOLS_ROOT (system tools are used).
# Works from a git worktree too (agents, see workflow/README.md): .tools/ is looked up in the worktree
# first, then in $SPICERUSH_TOOLS_ROOT (single-host simulation), then in the main checkout (git common dir).
# SPICERUSH_TOOLS_ROOT is always exported: run-server.sh / agent-setup.sh use it under `set -u`.
_sr_env() {
  local src root tr common d
  if [ -n "${ZSH_VERSION:-}" ]; then
    setopt local_options null_glob
    eval 'src="${(%):-%x}"'
  else
    src="${BASH_SOURCE[0]}"
  fi
  root="$(cd "$(dirname "$src")/.." && pwd)"
  export SPICERUSH_ROOT="$root"
  tr="$root"
  if [ ! -d "$tr/.tools" ] && [ -n "${SPICERUSH_TOOLS_ROOT:-}" ] && [ -d "$SPICERUSH_TOOLS_ROOT/.tools" ]; then
    tr="$SPICERUSH_TOOLS_ROOT"
  fi
  if [ ! -d "$tr/.tools" ]; then
    common="$(git -C "$root" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
    if [ -n "$common" ] && command -v cygpath >/dev/null 2>&1; then common="$(cygpath -u "$common")"; fi  # C:/x breaks PATH
    if [ -n "$common" ] && [ -d "$(dirname "$common")/.tools" ]; then tr="$(dirname "$common")"; fi
  fi
  export SPICERUSH_TOOLS_ROOT="$tr"
  for d in "$tr"/.tools/jdk-25*; do
    [ -d "$d" ] || continue
    if command -v cygpath >/dev/null 2>&1; then export JAVA_HOME="$(cygpath -w "$d")"; else export JAVA_HOME="$d"; fi
    export PATH="$d/bin:$PATH"; break
  done
  for d in "$tr"/.tools/apache-maven-*; do
    if [ -d "$d" ]; then export PATH="$d/bin:$PATH"; break; fi
  done
  if [ -d "$tr/.tools/go/bin" ]; then export PATH="$tr/.tools/go/bin:$PATH" GOPATH="$tr/.tools/gopath"; fi
  if [ -d "$tr/.tools/uv" ]; then export PATH="$tr/.tools/uv:$PATH"; fi
  if [ -d "$tr/.tools/gh/bin" ]; then export PATH="$tr/.tools/gh/bin:$PATH"; fi
}
_sr_env
unset -f _sr_env
