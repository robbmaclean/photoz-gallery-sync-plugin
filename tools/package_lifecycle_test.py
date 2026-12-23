"""End-to-end package lifecycle test of the built wheel with the real pipx (Debian Trixie, like the Raspberry Pi).

Runs the exact operator commands documented in README.md against a photobooth-app installed with pipx:
install, native plugin discovery, upgrade, install a specific version (rollback), uninstall, a pipx environment
rebuild, any release of the supported photobooth-app major, refusal on a missing photobooth-app or another major,
and no changes to photobooth-app or its
dependencies. Raspberry Pi OS ships /etc/pip.conf with an extra index (piwheels); the test adds an equivalent
extra index so the commands are proven not to pull photobooth-app from another index.

Local:  docker compose run --rm package-test                 (uses ./dist, publishes it to a local test index)
Remote: python tools/package_lifecycle_test.py --find-links https://packages.example.com/python/simple/<project>/ --version 1.2.3
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import publish_python_index as pub  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
PROJECT = "photoz-gallery-sync-plugin"
PHOTOBOOTH = "photobooth-app"
PHOTOBOOTH_VERIFIED = "9.2.2"
PHOTOBOOTH_OTHER = "9.2.1"  # a real, different release of the supported major: must install and run
PHOTOBOOTH_WRONG_MAJOR = "8.7.0"  # a real release of another major: must be refused


class Lifecycle:
    def __init__(self, work: Path, find_links: str) -> None:
        self.work = work
        self.find_links = find_links
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("PIP_", "PIPX_")) and k != "VIRTUAL_ENV"}
        self.env["PATH"] = os.pathsep.join(p for p in os.environ["PATH"].split(os.pathsep) if not p.startswith("/opt/venv"))
        self.env.update(
            PIPX_HOME=str(work / "pipx"),
            PIPX_BIN_DIR=str(work / "bin"),
            PIPX_MAN_DIR=str(work / "man"),
            PIPX_DEFAULT_PYTHON="/usr/bin/python3",
        )
        self.pip_args = f"--isolated --no-index --find-links={find_links}"
        self.data_dir = work / "photobooth-data"

    # ---- the documented operator commands (keep identical to README.md)
    def install(self, env=None) -> subprocess.CompletedProcess:
        return self.pipx("inject", PHOTOBOOTH, PROJECT, f"--pip-args={self.pip_args}", check=False, env=env)

    def upgrade(self, env=None) -> subprocess.CompletedProcess:
        return self.pipx("inject", "--force", PHOTOBOOTH, PROJECT, f"--pip-args={self.pip_args} --upgrade", check=False, env=env)

    def install_version(self, version: str) -> subprocess.CompletedProcess:
        return self.pipx("inject", "--force", PHOTOBOOTH, f"{PROJECT}=={version}", f"--pip-args={self.pip_args}", check=False)

    def uninstall(self) -> subprocess.CompletedProcess:
        # --leave-deps is essential: without it pipx also uninstalls photobooth-app (our declared dependency)
        return self.pipx("uninject", "--leave-deps", PHOTOBOOTH, PROJECT, check=False)

    # ---- helpers
    def pipx(self, *args: str, check: bool = True, env=None, quiet: bool = False) -> subprocess.CompletedProcess:
        if not quiet:
            print(f"$ pipx {' '.join(args)}", flush=True)
        result = subprocess.run(["pipx", *args], env=env or self.env, capture_output=True, text=True)
        output = (result.stdout + result.stderr).strip()
        if output and not (quiet and result.returncode == 0):
            print("  " + output.replace("\n", "\n  ")[-3000:], flush=True)
        if check and result.returncode != 0:
            raise AssertionError(f"pipx {' '.join(args)} failed")
        return result

    def freeze(self) -> dict[str, str]:
        out = self.pipx("runpip", PHOTOBOOTH, "list", "--format=json", quiet=True).stdout
        return {p["name"].lower(): p["version"] for p in json.loads(out[out.index("[") :])}

    def inspect(self, *, start: bool = False, duplicate: bool = True) -> dict:
        python = self.work / "pipx" / "venvs" / PHOTOBOOTH / "bin" / "python"
        cmd = [str(python), str(REPO / "tools" / "check_installed_plugin.py"), "--data-dir", str(self.data_dir)]
        cmd += ["--duplicate-copy"] if duplicate else []
        cmd += ["--start"] if start else []
        result = subprocess.run(cmd, env=self.env, capture_output=True, text=True, cwd=self.work)
        if result.returncode != 0:
            raise AssertionError(f"plugin inspection failed:\n{result.stdout}\n{result.stderr[-3000:]}")
        report = json.loads(result.stdout.strip().splitlines()[-1])
        print(f"  plugin report: {report}", flush=True)
        return report


def expect(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)
    print(f"ok - {message}", flush=True)


def build_wheel(out: Path, app_version: str, branch: str = "main", build_number: str = "1") -> tuple[Path, str]:
    """Build a wheel the way CI does (APP_VERSION/APP_BRANCH/APP_BUILD_NUMBER; the source tree is not changed)."""
    src = out / "src"
    shutil.copytree(REPO / "photoz_gallery_sync_plugin", src / "photoz_gallery_sync_plugin", ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("pyproject.toml", "README.md", "hatch_build.py"):
        shutil.copy(REPO / name, src / name)
    build = [sys.executable, "-m", "build", "--wheel", "--no-isolation", "--outdir", str(out / "dist")]
    env = dict(os.environ, APP_VERSION=app_version, APP_BRANCH=branch, APP_BUILD_NUMBER=build_number)
    subprocess.run(build, cwd=src, check=True, capture_output=True, env=env)
    wheel = next((out / "dist").glob("*.whl"))
    return wheel, pub.wheel_metadata(wheel)["version"]


def serve(directory: Path) -> str:
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass

    handler = functools.partial(QuietHandler, directory=str(directory))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}"


def simulate_raspberry_pi_os_pip_conf() -> None:
    # Raspberry Pi OS: /etc/pip.conf -> [global] extra-index-url=https://www.piwheels.org/simple
    # PyPI stands in for piwheels here: both serve photobooth-app, which our commands must never pull.
    Path("/etc/pip.conf").write_text("[global]\nextra-index-url=https://pypi.org/simple\n")


def full_lifecycle(lc: Lifecycle, v1: str, versions: dict[str, str], release) -> None:
    v2, pre, final = versions["next"], versions["prerelease"], versions["final"]
    lc.data_dir.mkdir(parents=True, exist_ok=True)

    result = lc.install()
    expect(result.returncode != 0, "install fails when no photobooth-app pipx environment exists")
    expect(not (lc.work / "pipx" / "venvs" / PHOTOBOOTH).exists(), "a failed install does not create a photobooth-app environment")

    lc.pipx("install", f"{PHOTOBOOTH}=={PHOTOBOOTH_VERIFIED}")
    baseline = lc.freeze()

    expect(lc.install().returncode == 0, "install command succeeds")
    after = lc.freeze()
    expect(set(after) - set(baseline) == {PROJECT} and all(after[k] == v for k, v in baseline.items()), "install only adds the plugin")
    report = lc.inspect(start=True)
    expect(report["registered"] and report["class"] == "PhotozGallerySyncV9", "photobooth-app discovers the plugin natively")
    expect(report["copies"] == 1, "a duplicate copy in ./plugins/ is not registered twice")
    expect(report["configurable"], "plugin configuration is available in the Admin Center")
    expect(report["plugin_version"] == v1 and str(report["status"]).startswith("running"), f"version {v1} starts")
    state = lc.data_dir / "photoz-gallery-sync" / "state.sqlite"
    expect(state.is_file(), "plugin state lives in the photobooth-app data directory")

    release("next")  # a new release appears in the package index
    expect(lc.upgrade().returncode == 0, "upgrade command succeeds")
    after = lc.freeze()
    expect(after[PROJECT] == v2 and {k: v for k, v in after.items() if k != PROJECT} == baseline, f"upgrade to {v2} changes only the plugin")
    report = lc.inspect()
    expect(report["plugin_version"] == v2 and report["display_version"] == f"{v2} (lifecycle)", "upgraded version is discovered with its build stamp")

    # manual pre-release from a branch: only installed when asked for explicitly, then replaced by the production release
    release("prerelease")
    expect(lc.upgrade().returncode == 0 and lc.freeze()[PROJECT] == v2, f"upgrade command ignores the newer pre-release {pre}")
    expect(lc.install_version(pre).returncode == 0 and lc.freeze()[PROJECT] == pre, f"pre-release {pre} installs with its exact version")
    expect(lc.inspect()["display_version"] == f"{pre} (lifecycle)", "pre-release reports its version on the dashboard")
    release("final")
    expect(lc.upgrade().returncode == 0 and lc.freeze()[PROJECT] == final, f"upgrade command moves from the pre-release to {final}")

    expect(lc.install_version(v1).returncode == 0, f"install-specific-version command (rollback to {v1}) succeeds")
    expect(lc.freeze()[PROJECT] == v1 and lc.inspect()["plugin_version"] == v1, f"rolled back to {v1}")

    lc.pipx("reinstall", PHOTOBOOTH)
    rebuilt = lc.freeze()
    expect(rebuilt.get(PROJECT) == v1 and rebuilt[PHOTOBOOTH] == PHOTOBOOTH_VERIFIED, "pipx reinstall keeps the plugin and photobooth-app version")

    expect(lc.uninstall().returncode == 0, "uninstall command succeeds")
    expect(lc.freeze() == baseline, "uninstall restores the original environment (photobooth-app kept)")
    expect(state.is_file(), "plugin state is preserved after uninstall")

    # any release of the supported major installs and runs; nothing about photobooth-app changes, even with extra indexes
    hostile = dict(lc.env, PIP_EXTRA_INDEX_URL="https://pypi.org/simple", PIP_INDEX_URL="https://pypi.org/simple")
    lc.pipx("runpip", PHOTOBOOTH, "install", "--no-deps", f"{PHOTOBOOTH}=={PHOTOBOOTH_OTHER}")
    before = lc.freeze()
    expect(lc.install(env=hostile).returncode == 0, f"install succeeds on photobooth-app {PHOTOBOOTH_OTHER} (same major) despite extra indexes")
    after = lc.freeze()
    expect(set(after) - set(before) == {PROJECT} and all(after[k] == v for k, v in before.items()), f"photobooth-app {PHOTOBOOTH_OTHER} is kept")
    expect(lc.upgrade(env=hostile).returncode == 0 and lc.freeze()[PHOTOBOOTH] == PHOTOBOOTH_OTHER, "upgrade keeps photobooth-app unchanged")
    report = lc.inspect(start=True)
    expect(str(report["status"]).startswith(f"running (photobooth-app {PHOTOBOOTH_OTHER}, unverified"), "plugin runs on an untested 9.x release")
    expect(lc.uninstall().returncode == 0 and lc.freeze() == before, "uninstall restores the environment")

    # a different major version is refused before anything changes
    lc.pipx("runpip", PHOTOBOOTH, "install", "--no-deps", f"{PHOTOBOOTH}=={PHOTOBOOTH_WRONG_MAJOR}")
    before = lc.freeze()
    expect(lc.install(env=hostile).returncode != 0, f"install fails on photobooth-app {PHOTOBOOTH_WRONG_MAJOR} (other major) despite extra indexes")
    expect(lc.freeze() == before, f"photobooth-app {PHOTOBOOTH_WRONG_MAJOR} and its dependencies are left unchanged")
    expect(state.is_file(), "plugin state is still preserved")


def quick_check(lc: Lifecycle, version: str, display_version: str | None) -> None:
    lc.data_dir.mkdir(parents=True, exist_ok=True)
    lc.pipx("install", f"{PHOTOBOOTH}=={PHOTOBOOTH_VERIFIED}")
    baseline = lc.freeze()
    expect(lc.install_version(version).returncode == 0, f"published {version} installs from {lc.find_links}")
    after = lc.freeze()
    expect(set(after) - set(baseline) == {PROJECT} and after[PROJECT] == version, "install only adds the plugin")
    report = lc.inspect(start=True)
    expect(report["registered"] and str(report["status"]).startswith("running"), "published package is discovered and starts")
    if display_version:
        expect(report["display_version"] == display_version, f"published package reports version {display_version!r}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--wheel-dir", type=Path, help="directory with the built wheel (full lifecycle test)")
    parser.add_argument("--find-links", help="published project index URL (post-publish verification)")
    parser.add_argument("--version", help="version expected at --find-links")
    parser.add_argument("--display-version", help="build version the installed plugin must report (APP_VERSION)")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="package-test-") as tmp:
        work = Path(tmp)
        simulate_raspberry_pi_os_pip_conf()
        if args.find_links:
            quick_check(Lifecycle(work, args.find_links), args.version, args.display_version)
        else:
            wheels = sorted((args.wheel_dir or REPO / "dist").glob("*.whl"))
            if len(wheels) != 1:
                raise SystemExit("expected exactly one wheel in the wheel directory; run 'docker compose run --rm build' first")
            v1 = pub.wheel_metadata(wheels[0])["version"]
            major, minor, patch = (int(x) for x in re.match(r"(\d+)\.(\d+)\.(\d+)", v1).groups())
            following, after_that = f"{major}.{minor}.{patch + 1}", f"{major}.{minor}.{patch + 2}"
            built = {
                "next": build_wheel(work / "next", f"{following} (lifecycle)"),
                "prerelease": build_wheel(work / "pre", f"{after_that}-feature-x.1 (lifecycle)", "feature/x", "7"),
                "final": build_wheel(work / "final", f"{after_that} (lifecycle)"),
            }
            site = work / "site"
            remote = pub.LocalRemote(str(site / "python"))
            pub.publish(remote, wheels[0], policy="any")
            find_links = f"{serve(site)}/python/simple/{PROJECT}/"

            def release(name: str) -> None:
                pub.publish(remote, built[name][0], policy="prerelease")

            full_lifecycle(Lifecycle(work, find_links), v1, {name: version for name, (_, version) in built.items()}, release)
    print("package lifecycle test passed", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
