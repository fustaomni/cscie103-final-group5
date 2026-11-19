#!/bin/sh
# script/bootstrap.sh
# One command sets this project up on macOS, Linux or WSL2 (D.528): the flake's pinned toolchain,
# then the project's own setup. Safe to rerun: each step does only what is still missing.
set -eu

say() { printf '%s\n' "$*"; }
fail() {
  printf 'bootstrap: %s\n' "$*" >&2
  exit 1
}

case "$(uname -s)" in
  Darwin | Linux) ;;
  *) fail "unsupported system $(uname -s): on Windows, run script/bootstrap.ps1 from PowerShell" ;;
esac

case "$(pwd)" in
  /mnt/[a-z]/*) fail "this checkout is on a Windows drive ($(pwd)); clone it inside the WSL home" ;;
esac

[ -f flake.nix ] || fail "run this from the project's root, where flake.nix is"

daemon=/nix/var/nix/profiles/default/etc/profile.d/nix-daemon.sh
if ! command -v nix >/dev/null 2>&1 && [ -e "$daemon" ]; then
  . "$daemon"
fi

if ! command -v nix >/dev/null 2>&1; then
  say "Nix is not installed. It provides every tool this project pins, the same on every machine."
  say "The Determinate Systems installer creates /nix; /nix/nix-installer uninstall removes it."
  printf 'Install Nix now? [y/N] '
  read -r answer || answer=""
  case "$answer" in
    y | Y | yes) curl -fsSL https://install.determinate.systems/nix | sh -s -- install ;;
    *) fail "Nix is required; rerun this once it is installed" ;;
  esac
  . "$daemon"
fi

say "building the pinned toolchain and setting the project up (the first run downloads it)..."
MISE_TRUSTED_CONFIG_PATHS="$(pwd)" nix develop --command mise run setup
say "done: 'nix develop' enters the toolchain; 'mise run run tasks:list' lists what it can do"
