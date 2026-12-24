# Development

Docker-based development is mandatory: nothing is installed on the development computer except Git, an editor
and Docker (Compose). Docker is **not** used on the Raspberry Pi. Commands are in the README
([Local development quick start](../README.md#local-development-quick-start)).

## Environment

- `docker/Dockerfile`: `debian:trixie-slim` + Debian's `python3` (3.13.5, same as Raspberry Pi OS Trixie) + `pipx`
  (1.7.x, same as the Pi). Tools and photobooth-app 9.2.2 live in `/opt/venv`, installed from the pinned
  `requirements/dev.txt` (generated from `requirements/dev.in` by `docker compose run --rm lock`).
- `docker/entrypoint.sh` installs the bind-mounted source in editable mode (`pip install -e`, hatchling `.pth`)
  on every run, so photobooth-app discovers the plugin through its real `photobooth11` entry point. Nothing is
  written into the source tree except by `format`, `build` (`dist/`) and `lock`.
- Compose services (`compose.yaml`): `test`, `unit`, `integration`, `lint`, `format`, `build`, `package-test`,
  `shell`, `lock`. A named volume caches pip downloads.
- `.devcontainer/devcontainer.json` opens the `shell` service in VS Code (provided for convenience, not yet tested).
- Tested on Windows x86-64 (Docker Desktop). macOS on Apple Silicon builds a native arm64 image from the same files
  (all dependencies have aarch64 wheels; CI exercises arm64 via QEMU); not yet tried on a Mac.

## Layout

```
photoz_gallery_sync_plugin/      the plugin (only this goes into the wheel)
  photoz_gallery_sync.py  entry module (photobooth11 entry point; its name is the Admin Center tab label)
  adapters/                      photobooth-app version-specific code
  core/                          version-independent logic
tests/                           pytest suite (fakes, mock gallery, real photobooth-app integration)
tools/                           package lifecycle test, plugin inspector, index publisher, release tag check, lock
docker/  compose.yaml            development environment
.github/workflows/               CI and release
```

## Tests

| Layer | Command | What it covers |
|---|---|---|
| Unit | `docker compose run --rm unit` | Engine, store, retention, deletion, tokens, publisher with `tests/fakes.py` (simulated capture/edit/delete events) and `tests/mock_gallery.py` (HTTP server implementing the API contract). |
| Integration | `docker compose run --rm integration` | Real photobooth-app 9.2.2: entry-point discovery, Admin Center config, adapter contract, real hooks/DB/deletion end to end. |
| Package lifecycle | `docker compose run --rm build && docker compose run --rm package-test` | The built wheel with real pipx: install, discovery, start, upgrade, rollback, `pipx reinstall`, uninstall, a missing photobooth-app, another 9.x release (installs and runs) and another major (refused), all with a Raspberry Pi OS style extra index, no dependency changes. |
| Raspberry Pi | manual | [raspberry-pi-testing.md](raspberry-pi-testing.md) |

Every adapter must pass `tests/adapter_contract.py`. Test failure paths, not just success.

## CI and releases

- `.github/workflows/ci.yml` (*Build and release*): on pushes to `main`, pull requests and manual runs —
  GitVersion (full history checkout), image build, lint, unit, integration, wheel build with `APP_VERSION` +
  `twine check`, package lifecycle test, wheel artifact. arm64 (QEMU) runs the same tests on `main`/manual runs
  (slow, not a release gate). On `main` only: provenance attestation → `publish` (protected environment) → `release`
  (tag `vX.Y.Z` via the API, GitHub Release). Manual runs on other branches publish a pre-release (`X.Y.ZrcN` on
  `release/*`/`hotfix/*`, otherwise `X.Y.Z.devN+branch`, N = run number) to the package index only. See the README and [package-repository-setup.md](package-repository-setup.md).

## Versioning

No version is stored in the repository ([README → Versioning](../README.md#versioning)). `GitVersion.yml` (GitVersion 7)
computes SemVer from tags + Conventional Commits; CI passes `"<semVer> (<shortSha>)"` as `APP_VERSION` to the build.
`hatch_build.py` is both hatchling's version source (PEP 440 conversion with `APP_BRANCH` and `APP_BUILD_NUMBER`:
`X.Y.Z-label.N` → `X.Y.ZrcB` on release/hotfix branches, else `X.Y.Z.devB+label`, B = run number; unset →
`0.0.0+local`, invalid → build fails) and a wheel build hook that adds `_build_info.py` (display version) to the
wheel only; `photoz_gallery_sync_plugin.__version__` reads it and falls back to `dev`. The publisher accepts final `X.Y.Z` versions, CI pre-releases only with
`--allow-prerelease`, and never local builds.

Check the version for the current checkout: `docker run --rm -e DO_NOT_TRACK=1 -v "${PWD}:/repo" gittools/gitversion:7.0.2 /repo --output json --show-variable SemVer`.
To test scenarios, build a scratch repository in a Docker volume (sample tags and feat/fix/breaking commits, a
feature branch) and run the same image against it. GitVersion runs as uid 10001, so the volume must be owned by that
user, and git in other containers then needs `safe.directory`.
- Third-party actions are pinned to commit SHAs; workflows default to read-only permissions; credentials exist only
  in the protected `package-repository` environment. Validate workflow changes with
  `docker run --rm -v "${PWD}:/repo" -w /repo rhysd/actionlint:latest`.

## Changing supported photobooth-app versions

1. Inspect the upstream source diff for the integration points in [compatibility.md](compatibility.md).
2. Put the version in `requirements/dev.in`, run `lock`, `build`, `test`, `package-test`; adapt the adapter.
3. New 9.x release: add it to `VERIFIED_VERSIONS` (no dependency change needed). New major: add it to
   `SUPPORTED_MAJORS`, adjust the `photobooth-app` dependency in `pyproject.toml` (a test keeps them in sync) and add an
   adapter. Update `PHOTOBOOTH_*` in `tools/package_lifecycle_test.py`, README and compatibility.md.
4. Run the Raspberry Pi checklist, then release.
