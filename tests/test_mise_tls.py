# tests/test_mise_tls.py
"""The devShell's mise verifies provenance on Darwin (F.239).

nixpkgs builds mise with its default native-tls feature, which on Darwin is Security.framework.
That stack stops at TLS 1.2 while Sigstore's TUF trust root is served over TLS 1.3 only, so every
GitHub attestation went unverified and tools:lock refused each new pin. flake.nix's miseFor builds
the pinned nixpkgs-mise package on Darwin with rustls-native-roots, as mise's release binaries
are built, and leaves Linux, whose native-tls is OpenSSL, on the cached package.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PINNED = "nixpkgs-mise.legacyPackages.${pkgs.stdenv.hostPlatform.system}.mise;"
FEATURES = 'cargoBuildFeatures = [ "rustls-native-roots" "vfox/vendored-lua" "self_update" ];'
DARWIN = "if pkgs.stdenv.hostPlatform.isDarwin then"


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


def test_the_shell_takes_mise_from_mise_for() -> None:
    """F.239: the devShell's packages carry mise only through miseFor, from the pinned input."""
    packages = _flake().split("packages = with pkgs; [", 1)[1].split("];", 1)[0]
    assert "(miseFor pkgs)" in packages
    assert "nixpkgs-mise" not in packages
    assert PINNED in _mise_for()


def test_darwin_mise_is_built_with_rustls_not_native_tls() -> None:
    """F.239: on Darwin, the default native-tls feature is dropped for rustls-native-roots."""
    darwin, _ = _branches()
    assert DARWIN in darwin
    assert "cargoBuildNoDefaultFeatures = true;" in darwin
    assert FEATURES in darwin
    assert "native-tls" not in darwin.replace("rustls-native-roots", "")


def test_linux_mise_is_the_pinned_package_unchanged() -> None:
    """F.239: Linux takes the cached pinned package, whose native-tls is OpenSSL."""
    _, linux = _branches()
    assert linux.strip() == "mise;"
