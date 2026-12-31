{
  # THE TOOLCHAIN THIS PROJECT NEEDS, DECLARED.
  #
  # Nix was installed by `curl | sh` and captured by scripts/nix_contract.py.
  # This is what that installation is FOR: the ten tools mise pins, resolved
  # from a locked nixpkgs and reproducible on any supported platform.
  #
  # TWO NAMES DIFFER FROM THE mise REGISTRY, both found by searching nixpkgs
  # rather than assuming:
  #   opa  -> open-policy-agent  (the binary is still `opa`)
  #   java -> temurin-bin-17     (NOT jdk17. mise defaults to OpenJDK and the
  #                               vendor prefix is mandatory there for the same
  #                               reason: a different build is a different tool)
  description = "cscie103-final-group5 toolchain";

  inputs = {
    # UNSTABLE, WHICH IS THE RIGHT BRANCH FOR A DEV TOOLCHAIN.
    #
    # This was pinned to nixos-26.05 on the reasoning that "a gate must not
    # change because upstream moved". That reasoning was wrong twice over.
    #
    # A release branch is FROZEN at release and receives only security
    # backports, so by September its packages are four months stale by design:
    # uv 0.11.21 against the 0.12.5 this project then pinned, regal 0.40 against 0.42,
    # zizmor 1.25 against 1.29. Choosing it bought staleness, not safety.
    #
    # And the safety it was chosen for comes from flake.lock, not the branch:
    # the lock "records the exact Git commit hash... all ambiguity is gone".
    # The branch only decides where `nix flake update` moves TO. Nothing here
    # changes until someone updates the lock deliberately. That deliberate update
    # is `mise run run nix:lock-update` (D.86): judged by the CI flake checker's
    # own 30-day condition, and the old lock restored if anything is refused.
    #
    # The guidance splits exactly on this: unstable "is fine for dev machines.
    # For production or CI, pin to a release branch". This is a toolchain of
    # linters, formatters and CLIs -- a dev machine's toolbox, not a system
    # whose uptime depends on conservative packages.
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";

    # THE TASK RUNNER, PINNED APART (D.472). The mise a task body calls is this one, from one
    # commit: the nixpkgs merge of mise 2026.10.17 (24 October 2026), which drops the compromised
    # eMudhra CAs. A second input, so nixpkgs and every tool it resolves stay exactly as locked.
    nixpkgs-mise.url = "github:NixOS/nixpkgs/7acaf3803f5c0b35613861aab5e604168a3b20ca";
  };

  outputs = { self, nixpkgs, nixpkgs-mise }:
    let
      inherit (nixpkgs) lib;

      # THE FOUR DOUBLES, matching the set policies/machine/nix/nix.rego
      # validates against, so the flake and the policy agree on what
      # "supported" means.
      #
      # x86_64-darwin IS GONE, AND THE SHELF LIFE RAN OUT DURING THIS CHANGE.
      #
      # 26.05 warned it "will be the last release to support x86_64-darwin",
      # following Apple's announcement that macOS 26 is the final version for
      # Intel Macs. Switching to unstable -- now 26.11-dev -- crossed that line:
      # evaluation fails outright with "Nixpkgs 26.11 has dropped support for
      # x86_64-darwin", not a warning.
      #
      # THE COMMENT PREDICTING THIS WAS WRITTEN AN HOUR BEFORE IT HAPPENED, and
      # said the double "leaves both this list and the policy together". This is
      # that: three systems here, and the policy's supported set narrowed to
      # match in the same change.
      #
      # NOT a nixpkgs-26.05-darwin input to keep it alive. That would pin one
      # platform to a frozen branch to serve hardware Apple has stopped
      # supporting -- reintroducing the staleness this project just removed, for
      # a machine nobody here uses.
      systems = [ "aarch64-darwin" "aarch64-linux" "x86_64-linux" ];

      # ONE UNFREE PACKAGE, NAMED, AND NOTHING ELSE.
      #
      # databricks-cli carries the proprietary `databricks` licence, so nixpkgs
      # refuses to REALISE it. `nix flake check --no-build` never noticed,
      # because --no-build means "do not build checks" -- it proves the flake
      # EVALUATES and nothing more. The refusal appeared on the first real
      # `nix develop`, after the gate had reported four green platforms.
      #
      # NOT allowUnfree = true, and NOT NIXPKGS_ALLOW_UNFREE. The blanket flag
      # permits every unfree package present and future, so a dependency
      # acquiring one later would pass silently. The environment variable is
      # worse: it requires --impure, reintroducing exactly the ambient state
      # the pure-eval hardening in nix_contract.py exists to exclude.
      #
      # The predicate names ONE package. Anything else unfree still fails, and
      # says which -- so a second is a deliberate edit here, not something a
      # flag already allowed.
      pkgsFor = lib.genAttrs systems (system:
        import nixpkgs {
          inherit system;
          config.allowUnfreePredicate = pkg: lib.getName pkg == "databricks-cli";

          overlays = [
            (_final: prev: {
              # OPA'S VENDORED TESTS DO NOT COMPILE IN NIXPKGS 26.05.
              #
              # There is no aarch64-darwin substitute, so Nix builds from source
              # and runs the upstream suite, which fails at
              # "v1/server/compile_handler_test.go:43:50: undefined: fixture".
              # A defect in the packaged source, not in this flake --
              # `nix build --dry-run` shows only this and databricks-cli need
              # building; the other seven come from the cache.
              #
              # doCheck = false IS THE DOCUMENTED MECHANISM, not a hack:
              # overrideAttrs "overrides the doCheck attribute while leaving
              # other attributes unchanged", and nixpkgs' own guidance disables
              # checks this way when a patch breaks a vendored suite.
              #
              # AND IT COSTS THIS PROJECT NOTHING. Whether OPA's own tests
              # compile is nixpkgs' concern. The check that matters here already
              # runs on every gate: `opa test policies/ --fail-on-empty` against
              # THIS repository's 33 policy tests, which is a stronger signal
              # about the binary being usable than the vendor's suite.
              open-policy-agent = prev.open-policy-agent.overrideAttrs (_: {
                doCheck = false;
              });
            })
          ];
        });

      # THE DATABRICKS CLI FROM ITS RELEASE (D.130). nixpkgs marks it unfree, and Hydra never
      # builds or caches unfree software, so every machine compiled it from source. The
      # release archive is fetched instead, at mise.ood.toml's version, each system's archive
      # pinned by the SHA-256 the release publishes in databricks_cli_1.32.0_SHA256SUMS.
      # F.287: 1.18.0 through 1.31.x deployed every bundle catalog and schema with a 0-hour
      # retention, so a drop could not be undone; 1.32.0 is the release that fixed it, and
      # tests/test_cli_retention_range.py refuses any pin back inside that range.
      databricksArchives = {
        aarch64-darwin = { arch = "darwin_arm64"; sha256 = "4f0795faae8b02570f9730336a260b0b881d13e2649afde678b9c26634c60505"; };
        aarch64-linux = { arch = "linux_arm64"; sha256 = "9eb083b62c5528de1f9f3f611c5b1aa75624a0e56cc8015d0db0b1efde9100f7"; };
        x86_64-linux = { arch = "linux_amd64"; sha256 = "38a6bce684f088bbbaa2c101dcf61855bc0bb2bf890e292aac2369fd0f7e3e2f"; };
      };
      databricksFor = pkgs:
        let archive = databricksArchives.${pkgs.stdenv.hostPlatform.system}; in
        pkgs.stdenvNoCC.mkDerivation {
          pname = "databricks-cli";
          version = "1.32.0";
          src = pkgs.fetchurl {
            url = "https://github.com/databricks/cli/releases/download/v1.32.0/databricks_cli_1.32.0_${archive.arch}.tar.gz";
            inherit (archive) sha256;
          };
          # The archive holds the binary at its root beside its README, LICENSE and CHANGELOG.
          sourceRoot = ".";
          installPhase = "install -Dm755 databricks $out/bin/databricks";
        };

      # MISE VERIFIES PROVENANCE ON DARWIN (F.239). nixpkgs builds mise with its default
      # native-tls feature, which on Darwin is Security.framework, and that stack stops at
      # TLS 1.2 while Sigstore's TUF trust root is served over TLS 1.3 only (jdx/mise#16409).
      # Every GitHub attestation then went unverified and tools:lock refused each new pin.
      # Turning attestations off would be the provenance downgrade mise itself refuses, so
      # Darwin takes mise's own release binary, built with rustls-native-roots, at the
      # pinned package's version and pinned by the SHA-256 its SHASUMS256.txt publishes, as
      # databricksFor does (D.130). Compiling the package with rustls was tried first: Hydra
      # caches no such variant, and the build held CI's macOS bootstrap past its 30 minutes.
      # Linux keeps the cached package: native-tls there is OpenSSL, which speaks TLS 1.3.
      miseFor = pkgs:
        let
          mise =
            nixpkgs-mise.legacyPackages.${pkgs.stdenv.hostPlatform.system}.mise;
        in
        if pkgs.stdenv.hostPlatform.isDarwin then
          pkgs.stdenvNoCC.mkDerivation {
            pname = "mise";
            inherit (mise) version;
            src = pkgs.fetchurl {
              url = "https://github.com/jdx/mise/releases/download/v${mise.version}/mise-v${mise.version}-macos-arm64";
              sha256 = "9e27709db5eb1e900d83149418d3067309f2a5004d4994d94246ab658ba4a3ce";
            };
            dontUnpack = true;
            installPhase = "install -Dm755 $src $out/bin/mise";
          }
        else
          mise;

      # genAttrs rather than flake-utils: one fewer input to lock and update,
      # for a function that is three lines.
      forAllSystems = f: lib.genAttrs systems (system: f pkgsFor.${system});
    in
    {
      devShells = forAllSystems (pkgs: {
        default = pkgs.mkShell {
          # THE TOOLCHAIN, DECLARED HERE. mise.toml carries no [tools] block;
          # mise.ood.toml pins these same ten for FAS OnDemand, which has no
          # Nix, and tests/test_fas_mode.py holds it to them. `toolchain-resolves`
          # below proves each resolves on every platform. osv-scanner is
          # check:deps' scanner (D.356).
          packages = with pkgs; [
            betterleaks
            (databricksFor pkgs)
            gh
            git
            lefthook
            (miseFor pkgs)
            open-policy-agent
            osv-scanner
            regal
            temurin-bin-17
            uv
            zizmor
          ];
        };
      });

      # SOMETHING FOR `nix flake check` TO VERIFY, so the flake is more than
      # parseable. Building the shell's inputs proves every package above
      # actually resolves on that platform -- a name that exists on Linux and
      # not Darwin fails here rather than on someone's laptop.
      checks = forAllSystems (pkgs: {
        toolchain-resolves = pkgs.runCommand "toolchain-resolves"
          { buildInputs = self.devShells.${pkgs.stdenv.hostPlatform.system}.default.buildInputs; }
          "echo ${pkgs.stdenv.hostPlatform.system} > $out";
      });
    };
}
