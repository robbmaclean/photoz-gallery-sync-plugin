"""Publish a tested wheel to the static Python package repository (PEP 503 / Simple Repository API).

Layout under the Python repository root (e.g. ~/packages.robbmaclean.com/python on DreamHost):

    simple/index.html                         all projects
    simple/<project>/index.html               links with #sha256= and data-requires-python
    releases/<project>/<wheel>                immutable release files
    releases/<project>/manifest.json          release metadata (source for the project index)
    .publish.lock                             directory lock while publishing

Guarantees: only paths below the Python root are written; published files are never overwritten or deleted;
files are uploaded and verified before the indexes that reference them; indexes are replaced atomically
(rename); concurrent publishers are rejected by the lock. Re-publishing the identical file is a no-op.

Usage:
    python tools/publish_python_index.py --local-root /path/to/python dist/*.whl
    python tools/publish_python_index.py --ssh-target user@host --remote-root /home/user/packages.example.com/python \
        --ssh-key ~/.ssh/key --known-hosts ~/.ssh/known_hosts dist/*.whl
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path

WHEEL_RE = re.compile(r"^(?P<dist>[A-Za-z0-9_.]+)-(?P<version>[^-]+)-(?P<tags>py3-none-any)\.whl$")


class PublishError(RuntimeError):
    pass


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def wheel_metadata(path: Path) -> dict[str, str]:
    match = WHEEL_RE.match(path.name)
    if not match:
        raise PublishError(f"{path.name} is not a pure-Python (py3-none-any) wheel filename")
    with zipfile.ZipFile(path) as zf:
        meta_name = next(n for n in zf.namelist() if n.endswith(".dist-info/METADATA"))
        lines = zf.read(meta_name).decode().splitlines()
    fields = {}
    for line in lines:
        if not line:
            break
        key, _, value = line.partition(": ")
        fields.setdefault(key, value)
    if fields.get("Version") != match["version"]:
        raise PublishError(f"version in filename and METADATA differ for {path.name}")
    return {"name": fields["Name"], "version": fields["Version"], "requires_python": fields.get("Requires-Python", "")}


def project_index_html(project: str, files: list[dict]) -> str:
    links = []
    for f in sorted(files, key=lambda f: f["filename"]):
        href = f"../../releases/{project}/{f['filename']}#sha256={f['sha256']}"
        attrs = f' data-requires-python="{html.escape(f["requires_python"])}"' if f.get("requires_python") else ""
        links.append(f'    <a href="{html.escape(href)}"{attrs}>{html.escape(f["filename"])}</a><br>')
    return (
        "<!DOCTYPE html>\n<html>\n  <head>\n"
        '    <meta name="pypi:repository-version" content="1.0">\n'
        f"    <title>Links for {html.escape(project)}</title>\n  </head>\n  <body>\n"
        f"    <h1>Links for {html.escape(project)}</h1>\n" + "\n".join(links) + "\n  </body>\n</html>\n"
    )


def root_index_html(projects: list[str]) -> str:
    links = "\n".join(f'    <a href="{html.escape(p)}/">{html.escape(p)}</a><br>' for p in sorted(projects))
    return (
        "<!DOCTYPE html>\n<html>\n  <head>\n"
        '    <meta name="pypi:repository-version" content="1.0">\n'
        "    <title>Simple index</title>\n  </head>\n  <body>\n" + links + "\n  </body>\n</html>\n"
    )


# ------------------------------------------------------------------ transports
class Remote:
    """Runs POSIX shell commands and copies files under ``root``."""

    def __init__(self, root: str) -> None:
        self.root = root.rstrip("/")

    def path(self, rel: str) -> str:
        return f"{self.root}/{rel}" if rel else self.root

    def sh(self, command: str, check: bool = True) -> subprocess.CompletedProcess:
        raise NotImplementedError

    def put(self, local: Path, remote_path: str) -> None:
        raise NotImplementedError

    def read(self, rel: str) -> str | None:
        result = self.sh(f"cat {shlex.quote(self.path(rel))} 2>/dev/null", check=False)
        return result.stdout if result.returncode == 0 else None

    def exists(self, rel: str) -> bool:
        return self.sh(f"test -e {shlex.quote(self.path(rel))}", check=False).returncode == 0

    def sha256(self, rel: str) -> str:
        return self.sh(f"sha256sum {shlex.quote(self.path(rel))}").stdout.split()[0]

    def write_atomic(self, rel: str, content: str) -> None:
        with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8", newline="\n") as tmp:
            tmp.write(content)
        try:
            staging = f"{rel}.tmp-{os.getpid()}"
            self.put(Path(tmp.name), self.path(staging))
            self.sh(f"chmod 644 {shlex.quote(self.path(staging))} && mv -f {shlex.quote(self.path(staging))} {shlex.quote(self.path(rel))}")
        finally:
            os.unlink(tmp.name)


class LocalRemote(Remote):
    def sh(self, command: str, check: bool = True) -> subprocess.CompletedProcess:
        result = subprocess.run(["sh", "-c", command], capture_output=True, text=True)
        if check and result.returncode != 0:
            raise PublishError(f"command failed: {command}\n{result.stderr}")
        return result

    def put(self, local: Path, remote_path: str) -> None:
        self.sh(f"cp {shlex.quote(str(local))} {shlex.quote(remote_path)}")


class SshRemote(Remote):
    def __init__(self, root: str, target: str, key: str, known_hosts: str, port: int = 22) -> None:
        super().__init__(root)
        self.target = target
        # StrictHostKeyChecking=yes + a pinned known_hosts file verifies the server identity
        self.opts = [
            "-i", key, "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", f"UserKnownHostsFile={known_hosts}", "-o", "ConnectTimeout=30",
        ]  # fmt: skip
        self.port = port

    def sh(self, command: str, check: bool = True) -> subprocess.CompletedProcess:
        result = subprocess.run(["ssh", *self.opts, "-p", str(self.port), self.target, command], capture_output=True, text=True)
        if check and result.returncode != 0:
            raise PublishError(f"remote command failed ({result.returncode}): {command}\n{result.stderr}")
        return result

    def put(self, local: Path, remote_path: str) -> None:
        command = ["scp", *self.opts, "-P", str(self.port), "-q", str(local), f"{self.target}:{remote_path}"]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode != 0:
            raise PublishError(f"upload failed: {local.name}\n{result.stderr}")


# ------------------------------------------------------------------ publishing
FINAL_RE = re.compile(r"\d+\.\d+\.\d+")
PRERELEASE_RE = re.compile(r"\d+\.\d+\.\d+(rc\d+|\.dev\d+\+[a-z0-9]+(\.[a-z0-9]+)*)")


def check_version_policy(version: str, policy: str) -> None:
    """release: only X.Y.Z (main). prerelease: also CI pre-releases X.Y.ZrcN / X.Y.Z.devN+label. any: tests only."""
    if policy == "any" or FINAL_RE.fullmatch(version):
        return
    if policy == "prerelease" and PRERELEASE_RE.fullmatch(version):
        return
    allowed = "final X.Y.Z releases" if policy == "release" else "X.Y.Z, X.Y.ZrcN or X.Y.Z.devN+label versions built by CI"
    raise PublishError(f"version {version} is not publishable: only {allowed} are published (never local builds)")


def publish(remote: Remote, wheel: Path, *, now: str | None = None, release_url: str | None = None, policy: str = "release") -> str:
    meta = wheel_metadata(wheel)
    check_version_policy(meta["version"], policy)
    project = normalize(meta["name"])
    digest = sha256_of(wheel)
    lock = ".publish.lock"
    remote.sh(f"mkdir -p {shlex.quote(remote.root)}")
    if remote.sh(f"mkdir {shlex.quote(remote.path(lock))}", check=False).returncode != 0:
        raise PublishError(f"{remote.path(lock)} exists: another publish is running, or a previous one crashed (remove the directory then)")
    try:
        rel_dir = f"releases/{project}"
        rel_file = f"{rel_dir}/{wheel.name}"
        remote.sh(f"mkdir -p {shlex.quote(remote.path(rel_dir))} {shlex.quote(remote.path('simple/' + project))}")

        manifest_text = remote.read(f"{rel_dir}/manifest.json")
        if manifest_text is None:
            existing = remote.sh(f"ls {shlex.quote(remote.path(rel_dir))}", check=False).stdout.split()
            if any(name.endswith(".whl") for name in existing):
                raise PublishError(f"{rel_dir} contains wheels but no manifest.json; refusing to rebuild the index without it")
            manifest = {"project": project, "files": []}
        else:
            manifest = json.loads(manifest_text)
        known = {f["filename"]: f for f in manifest["files"]}

        if wheel.name in known and known[wheel.name]["sha256"] != digest:
            raise PublishError(f"{wheel.name} was already published with different content; versions are immutable")
        if remote.exists(rel_file):
            if remote.sha256(rel_file) != digest:
                raise PublishError(f"{rel_file} already exists on the server with different content; refusing to overwrite")
            outcome = "already published"
        else:
            staging = f"{rel_dir}/.{wheel.name}.uploading-{os.getpid()}"
            remote.put(wheel, remote.path(staging))
            if remote.sha256(staging) != digest:
                remote.sh(f"rm -f {shlex.quote(remote.path(staging))}", check=False)
                raise PublishError(f"uploaded {wheel.name} does not match its sha256")
            # ln fails if the target exists: no overwrite even if two publishers raced past the lock
            remote.sh(
                f"chmod 644 {shlex.quote(remote.path(staging))} && ln {shlex.quote(remote.path(staging))} {shlex.quote(remote.path(rel_file))}"
                f" && rm -f {shlex.quote(remote.path(staging))}"
            )
            outcome = "published"

        if wheel.name not in known:
            entry = {
                "filename": wheel.name,
                "version": meta["version"],
                "sha256": digest,
                "size": wheel.stat().st_size,
                "requires_python": meta["requires_python"],
                "published_at": now or datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            }
            if release_url:
                entry["github_release"] = release_url
            manifest["files"].append(entry)
            remote.write_atomic(f"{rel_dir}/manifest.json", json.dumps(manifest, indent=2) + "\n")

        remote.write_atomic(f"simple/{project}/index.html", project_index_html(project, manifest["files"]))
        projects = [p for p in remote.sh(f"ls -1 {shlex.quote(remote.path('simple'))}").stdout.split() if p != "index.html" and ".tmp-" not in p]
        remote.write_atomic("simple/index.html", root_index_html(projects))
        return outcome
    finally:
        remote.sh(f"rmdir {shlex.quote(remote.path(lock))}", check=False)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("wheels", nargs="+", type=Path)
    parser.add_argument("--local-root", help="publish into a local directory (tests, local preview)")
    parser.add_argument("--ssh-target", help="user@host")
    parser.add_argument("--ssh-port", type=int, default=22)
    parser.add_argument("--ssh-key")
    parser.add_argument("--known-hosts")
    parser.add_argument("--remote-root", help="absolute path of the Python repository root on the server")
    parser.add_argument("--release-url", help="GitHub Release URL recorded in the manifest")
    parser.add_argument("--allow-prerelease", action="store_true", help="also publish CI pre-releases (X.Y.ZrcN, X.Y.Z.devN+label)")
    args = parser.parse_args(argv)

    if args.local_root:
        remote: Remote = LocalRemote(str(Path(args.local_root).resolve()))
    elif args.ssh_target and args.remote_root and args.ssh_key and args.known_hosts:
        if not args.remote_root.startswith("/") or not args.remote_root.rstrip("/").endswith("/python"):
            raise SystemExit("--remote-root must be an absolute path ending in /python (publishing is scoped to the Python repository)")
        remote = SshRemote(args.remote_root, args.ssh_target, args.ssh_key, args.known_hosts, args.ssh_port)
    else:
        raise SystemExit("use --local-root, or --ssh-target/--remote-root/--ssh-key/--known-hosts")

    for wheel in args.wheels:
        try:
            outcome = publish(remote, wheel, release_url=args.release_url, policy="prerelease" if args.allow_prerelease else "release")
        except PublishError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"{wheel.name}: {outcome}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
