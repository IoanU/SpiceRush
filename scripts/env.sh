#!/usr/bin/env bash
# Source me (Git Bash / Linux / macOS; bash or zsh):   source scripts/env.sh
# Puts the portable toolchain from .tools/ (see scripts/setup-tools.sh) first on PATH.
# Without .tools/ it changes nothing beyond SPICERUSH_ROOT (system tools are used).
_sr_env() {
  local src root d
  if [ -n "${ZSH_VERSION:-}" ]; then
    setopt local_options null_glob
    eval 'src="${(%):-%x}"'
  else
    src="${BASH_SOURCE[0]}"
  fi
  root="$(cd "$(dirname "$src")/.." && pwd)"
  export SPICERUSH_ROOT="$root"
  for d in "$root"/.tools/jdk-25*; do
    [ -d "$d" ] || continue
    if command -v cygpath >/dev/null 2>&1; then export JAVA_HOME="$(cygpath -w "$d")"; else export JAVA_HOME="$d"; fi
    export PATH="$d/bin:$PATH"; break
  done
  for d in "$root"/.tools/apache-maven-*; do
    [ -d "$d" ] && export PATH="$d/bin:$PATH" && break
  done
  if [ -d "$root/.tools/go/bin" ]; then export PATH="$root/.tools/go/bin:$PATH" GOPATH="$root/.tools/gopath"; fi
  if [ -d "$root/.tools/uv" ]; then export PATH="$root/.tools/uv:$PATH"; fi
  if [ -d "$root/.tools/gh/bin" ]; then export PATH="$root/.tools/gh/bin:$PATH"; fi
}
_sr_env
unset -f _sr_env
