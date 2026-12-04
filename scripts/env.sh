#!/usr/bin/env bash
# Source me (Git Bash / Linux / macOS):   source scripts/env.sh
# Puts the portable toolchain from .tools/ (see scripts/setup-tools.sh) first on PATH.
# Works from a git worktree too (agents, see workflow/README.md): .tools/ is looked up in the
# worktree first, then in the main checkout (git common dir).
_SR_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export SPICERUSH_ROOT="$_SR_ROOT"
_TR="$_SR_ROOT"
# simulation of several machines on one host: reuse an existing toolchain
if [ ! -d "$_TR/.tools" ] && [ -n "${SPICERUSH_TOOLS_ROOT:-}" ] && [ -d "$SPICERUSH_TOOLS_ROOT/.tools" ]; then _TR="$SPICERUSH_TOOLS_ROOT"; fi
if [ ! -d "$_TR/.tools" ]; then
  _common="$(git -C "$_SR_ROOT" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
  [ -n "$_common" ] && command -v cygpath >/dev/null 2>&1 && _common="$(cygpath -u "$_common")"  # C:/x breaks PATH
  [ -n "$_common" ] && [ -d "$(dirname "$_common")/.tools" ] && _TR="$(dirname "$_common")"
fi
export SPICERUSH_TOOLS_ROOT="$_TR"
_jdk="$(ls -d "$_TR"/.tools/jdk-25* 2>/dev/null | head -1)"
_mvn="$(ls -d "$_TR"/.tools/apache-maven-* 2>/dev/null | head -1)"
if [ -n "$_jdk" ]; then
  if command -v cygpath >/dev/null 2>&1; then export JAVA_HOME="$(cygpath -w "$_jdk")"; else export JAVA_HOME="$_jdk"; fi
  export PATH="$_jdk/bin:$PATH"
fi
[ -n "$_mvn" ] && export PATH="$_mvn/bin:$PATH"
[ -d "$_TR/.tools/go/bin" ] && export PATH="$_TR/.tools/go/bin:$PATH" && export GOPATH="$_TR/.tools/gopath"
[ -d "$_TR/.tools/uv" ] && export PATH="$_TR/.tools/uv:$PATH"
[ -d "$_TR/.tools/gh/bin" ] && export PATH="$_TR/.tools/gh/bin:$PATH"
unset _jdk _mvn _SR_ROOT _TR _common
