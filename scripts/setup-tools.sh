#!/usr/bin/env bash
# Download a portable, checksum-verified toolchain into .tools/ (no admin rights, no PATH changes).
#   JDK 25 (Temurin) + Maven 3.9 -> game server;  Go -> reference playbot;  uv -> Python bots.
# Supported: Windows x64 (Git Bash) and Linux x64.  Re-running skips what is already there.
# Then:  source scripts/env.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; T="$ROOT/.tools"; mkdir -p "$T/dl"; cd "$T"
JDK_TAG="jdk-25.0.5.1%2B2"; JDK_VER="25.0.5.1_2"; MVN_VER="3.9.16"; GO_VER="1.27.4"; UV_VER="0.13.12"
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*) OS=windows; EXT=zip ;;
  Linux) OS=linux; EXT=tar.gz ;;
  *) echo "unsupported OS (install Java 25, Maven 3.9+, Go 1.22+, uv manually)"; exit 1 ;;
esac
fetch(){ [ -s "$2" ] || curl -fsSL --retry 3 -o "$2" "$1"; }
unpack(){ case "$1" in *.zip) unzip -q -o "$1" -d "$2" ;; *) mkdir -p "$2"; tar -xzf "$1" -C "$2" ;; esac; }

# --- JDK (Adoptium Temurin)
if ! ls -d jdk-25* >/dev/null 2>&1; then
  if [ $OS = windows ]; then f="OpenJDK25U-jdk_x64_windows_hotspot_${JDK_VER}.zip"; else f="OpenJDK25U-jdk_x64_linux_hotspot_${JDK_VER}.tar.gz"; fi
  u="https://github.com/adoptium/temurin25-binaries/releases/download/${JDK_TAG}/$f"
  fetch "$u" "dl/$f"; fetch "$u.sha256.txt" "dl/$f.sha256"
  echo "$(cut -d' ' -f1 "dl/$f.sha256")  dl/$f" | sha256sum -c -
  unpack "dl/$f" .
fi
# --- Maven
if [ ! -d "apache-maven-$MVN_VER" ]; then
  f="apache-maven-$MVN_VER-bin.zip"; u="https://repo.maven.apache.org/maven2/org/apache/maven/apache-maven/$MVN_VER/$f"
  fetch "$u" "dl/$f"; fetch "$u.sha512" "dl/$f.sha512"
  echo "$(cut -c1-128 "dl/$f.sha512")  dl/$f" | sha512sum -c -
  unpack "dl/$f" .
fi
# --- Go
if [ ! -x go/bin/go ] && [ ! -x go/bin/go.exe ]; then
  f="go$GO_VER.$OS-amd64.$EXT"; fetch "https://go.dev/dl/$f" "dl/$f"
  sum=$(curl -fsSL "https://go.dev/dl/?mode=json&include=all" | tr -d '\n ' | grep -oE "\"filename\":\"${f//./\.}\"[^}]*\"sha256\":\"[0-9a-f]{64}" | grep -oE '[0-9a-f]{64}$')
  echo "$sum  dl/$f" | sha256sum -c -
  unpack "dl/$f" .
fi
# --- uv (Python toolchain manager; it installs the pinned Python itself)
if [ ! -d uv ]; then
  if [ $OS = windows ]; then f="uv-x86_64-pc-windows-msvc.zip"; else f="uv-x86_64-unknown-linux-gnu.tar.gz"; fi
  u="https://github.com/astral-sh/uv/releases/download/$UV_VER/$f"
  fetch "$u" "dl/$f"; fetch "$u.sha256" "dl/$f.sha256"
  echo "$(cut -d' ' -f1 "dl/$f.sha256")  dl/$f" | sha256sum -c -
  mkdir -p uv; unpack "dl/$f" uv
  [ $OS = linux ] && mv uv/uv-x86_64-unknown-linux-gnu/* uv/ && rmdir uv/uv-x86_64-unknown-linux-gnu
fi
# --- GitHub CLI (optional: repo creation / PRs)
GH_VER="2.106.1"
if [ ! -d gh ]; then
  if [ $OS = windows ]; then f="gh_${GH_VER}_windows_amd64.zip"; else f="gh_${GH_VER}_linux_amd64.tar.gz"; fi
  u="https://github.com/cli/cli/releases/download/v$GH_VER"
  fetch "$u/$f" "dl/$f"; fetch "$u/gh_${GH_VER}_checksums.txt" "dl/gh_checksums.txt"
  (cd dl && grep " $f\$" gh_checksums.txt | sha256sum -c -)
  mkdir -p gh; unpack "dl/$f" gh
  [ $OS = linux ] && mv gh/gh_${GH_VER}_linux_amd64/* gh/ && rmdir gh/gh_${GH_VER}_linux_amd64
fi
echo "toolchain ready in $T — now: source scripts/env.sh"
