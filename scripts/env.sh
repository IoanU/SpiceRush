#!/usr/bin/env bash
# Source me (Git Bash / Linux / macOS):   source scripts/env.sh
# Puts the portable toolchain from .tools/ (see scripts/setup-tools.sh) first on PATH.
_SR_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export SPICERUSH_ROOT="$_SR_ROOT"
_jdk="$(ls -d "$_SR_ROOT"/.tools/jdk-25* 2>/dev/null | head -1)"
_mvn="$(ls -d "$_SR_ROOT"/.tools/apache-maven-* 2>/dev/null | head -1)"
if [ -n "$_jdk" ]; then
  if command -v cygpath >/dev/null 2>&1; then export JAVA_HOME="$(cygpath -w "$_jdk")"; else export JAVA_HOME="$_jdk"; fi
  export PATH="$_jdk/bin:$PATH"
fi
[ -n "$_mvn" ] && export PATH="$_mvn/bin:$PATH"
[ -d "$_SR_ROOT/.tools/go/bin" ] && export PATH="$_SR_ROOT/.tools/go/bin:$PATH" && export GOPATH="$_SR_ROOT/.tools/gopath"
[ -d "$_SR_ROOT/.tools/uv" ] && export PATH="$_SR_ROOT/.tools/uv:$PATH"
[ -d "$_SR_ROOT/.tools/gh/bin" ] && export PATH="$_SR_ROOT/.tools/gh/bin:$PATH"
unset _jdk _mvn _SR_ROOT
