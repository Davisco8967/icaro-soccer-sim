#!/usr/bin/env bash
# Install Webots R2025a headless on Linux (Claude Code cloud sessions).
# Run once per session: bash scripts/cloud-setup.sh
set -u

if [ -x /usr/local/webots/webots ]; then
  echo "Webots already installed"
  exit 0
fi
if [ "$(uname)" != "Linux" ]; then
  echo "Not Linux: install Webots R2025a from https://cyberbotics.com"
  exit 1
fi

SUDO=""
[ "$(id -u)" -eq 0 ] || SUDO="sudo"
DEB=/tmp/webots_2025a_amd64.deb
URL=https://github.com/cyberbotics/webots/releases/download/R2025a/webots_2025a_amd64.deb

curl -fL --retry 3 -o "$DEB" "$URL" || { echo "Download failed (network policy?). Use unit tests + GitHub CI."; exit 1; }
$SUDO apt-get update -qq
DEBIAN_FRONTEND=noninteractive $SUDO apt-get install -y -qq "$DEB" xvfb make g++ || { echo "apt install failed"; exit 1; }
rm -f "$DEB"
echo "Webots R2025a installed in /usr/local/webots. Run: make test"
