# COMPASS: Toml

## Compass
A standard-library-only Go parser for TOML v1.0.0. It reads a TOML document on stdin and emits tagged JSON on stdout, so any caller can consume configuration data in a uniform typed form. It exists to be scored by the upstream toml-test conformance suite, where rejecting invalid input counts as heavily as accepting valid input.

## Constraints
- Input is UTF-8 TOML 1.0.0 on stdin; output is tagged JSON on stdout.
- The program takes no arguments, reads no configuration files, and produces no side effects.
- Invalid input exits non-zero with a diagnostic on stderr and nothing on stdout.
- The scoring entry point and harness scripts under `sources/` are read-only and hash-verified; never modify them.
- No network access at test time after the harness has been installed once.
- The module declares no `require` dependencies.

## Guardrails
- Never import any third-party TOML module, including BurntSushi, pelletier, or naoina.
- Never assert suite case counts; the scoring script's exit status is the sole verdict.
- Never filter, skip, or reinterpret conformance cases, and never change the entry point to pass.
- Derive the parser from the specification, not from another implementation.
- Treat rejection of invalid input as equal in weight to acceptance of valid input.

<!-- drydock:build-write-guardrail:start -->
## Build Write Guardrail

- Authorized build directory: `/home/barlo/projects/drydock/uat/Toml/runs/20261121.012912/build/toml`
- Authorized Target directory: `/home/barlo/projects/drydock/uat/Toml/runs/20261121.012912/workspace/targets/toml`
- Build agents have permission to create, modify, and remove files required by the active build block inside these authorized directories.
- No path outside these authorized directories may be modified.
- Protected Drydock artifacts:
  - `/home/barlo/projects/drydock/uat/Toml/runs/20261121.012912/workspace/targets/toml/blueprint/`
  - `/home/barlo/projects/drydock/uat/Toml/runs/20261121.012912/workspace/targets/toml/MANIFEST.md`
  - `/home/barlo/projects/drydock/uat/Toml/runs/20261121.012912/workspace/targets/toml/COMPASS.md`
  - `/home/barlo/projects/drydock/uat/Toml/runs/20261121.012912/workspace/targets/toml/QuarterDeck/`
  - `/home/barlo/projects/drydock/uat/Toml/runs/20261121.012912/workspace/targets/toml/evidence/`
<!-- drydock:build-write-guardrail:end -->
