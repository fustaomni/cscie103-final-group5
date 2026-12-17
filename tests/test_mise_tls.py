# tests/test_mise_tls.py
"""The devShell's mise verifies provenance on Darwin (F.239).

nixpkgs builds mise with its default native-tls feature, which on Darwin is Security.framework.
That stack stops at TLS 1.2 while Sigstore's TUF trust root is served over TLS 1.3 only, so every
GitHub attestation went unverified and tools:lock refused each new pin. flake.nix's miseFor gives
Darwin mise's own release binary, built with rustls-native-roots, at the pinned package's version
and by the digest the release publishes; Linux, whose native-tls is OpenSSL, keeps the package.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PINNED = "nixpkgs-mise.legacyPackages.${pkgs.stdenv.hostPlatform.system}.mise;"
RELEASE = "https://github.com/jdx/mise/releases/download/v${mise.version}/mise-v${mise.version}"
ASSET = "-macos-arm64"
DIGEST = re.compile(r'sha256 = "([0-9a-f]{64})";')
DARWIN = "if pkgs.stdenv.hostPlatform.isDarwin then"
SUMS = "https://github.com/jdx/mise/releases/download/v{0}/SHASUMS256.txt"


def _flake() -> str:
    return (ROOT / "flake.nix").read_text(encoding="utf-8")


def _mise_for() -> str:
    found = re.search(r"\n      miseFor = pkgs:\n(.*?)\n\n", _flake(), re.DOTALL)
    assert found is not None, "flake.nix defines no miseFor"
    return found.group(1)


def _branches() -> tuple[str, str]:
    darwin, separator, linux = _mise_for().partition("\n        else\n")
    assert separator, "miseFor has no else branch"
    return darwin, linux


def _digest() -> str:
    darwin, _ = _branches()
    found = DIGEST.search(darwin)
    assert found is not None, "Darwin's mise release is pinned by no SHA-256"
    return found.group(1)


def test_the_shell_takes_mise_from_mise_for() -> None:
    """F.239: the devShell's packages carry mise only through miseFor, from the pinned input."""
    packages = _flake().split("packages = with pkgs; [", 1)[1].split("];", 1)[0]
    assert "(miseFor pkgs)" in packages
    assert "nixpkgs-mise" not in packages
    assert PINNED in _mise_for()


def test_darwin_mise_is_built_with_rustls_not_native_tls() -> None:
    """F.239: Darwin takes mise's rustls release binary at the pinned version, never a compile."""
    darwin, _ = _branches()
    assert DARWIN in darwin
    assert "inherit (mise) version;" in darwin
    assert f'url = "{RELEASE}{ASSET}";' in darwin
    assert _digest() == "9e27709db5eb1e900d83149418d3067309f2a5004d4994d94246ab658ba4a3ce"
    assert "overrideAttrs" not in darwin


def test_linux_mise_is_the_pinned_package_unchanged() -> None:
    """F.239: Linux takes the cached pinned package, whose native-tls is OpenSSL."""
    _, linux = _branches()
    assert linux.strip() == "mise;"


@pytest.mark.integration
def test_the_darwin_digest_is_the_one_the_release_publishes() -> None:
    """F.239: the pinned digest is the one SHASUMS256.txt lists for the macOS arm64 binary."""
    version = re.search(r'^version="([^"]+)"$', (ROOT / "mise.toml").read_text(), re.MULTILINE)
    assert version is not None, "mise:bootstrap pins no version"
    url = SUMS.format(version.group(1))
    command = ["curl", "--fail", "--silent", "--show-error", "--location", "--max-time", "60", url]
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    assert done.returncode == 0, (url, done.stderr)
    asset = f"./mise-v{version.group(1)}{ASSET}"
    listed = {name: digest for digest, name in (line.split() for line in done.stdout.splitlines())}
    assert listed.get(asset) == _digest(), (asset, listed.get(asset))
