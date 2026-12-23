"""Static package index publisher (tools/publish_python_index.py), exercised against a local directory."""

from __future__ import annotations

import html.parser
import json
import shutil
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
import publish_python_index as pub  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("sha256sum") is None, reason="needs a POSIX shell (run in the Docker dev environment)")


def make_wheel(directory: Path, version: str, payload: bytes = b"x") -> Path:
    path = directory / f"photoz_gallery_sync_plugin-{version}-py3-none-any.whl"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(
            f"photoz_gallery_sync_plugin-{version}.dist-info/METADATA",
            f"Metadata-Version: 2.4\nName: photoz-gallery-sync-plugin\nVersion: {version}\nRequires-Python: >=3.11\n\n",
        )
        zf.writestr("photoz_gallery_sync_plugin/__init__.py", payload)
    return path


class Links(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[dict] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.append(dict(attrs))


def links(path: Path) -> list[dict]:
    parser = Links()
    parser.feed(path.read_text())
    return parser.links


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "site" / "python"
    return pub.LocalRemote(str(root)), root


def test_publishes_immutable_files_and_pep503_indexes(tmp_path, repo):
    remote, root = repo
    w1, w2 = make_wheel(tmp_path, "1.0.0", b"a"), make_wheel(tmp_path, "1.0.1", b"b")
    assert pub.publish(remote, w1) == "published"
    assert pub.publish(remote, w2) == "published"

    project = links(root / "simple" / "photoz-gallery-sync-plugin" / "index.html")
    assert [link["href"].split("#")[0] for link in project] == [f"../../releases/photoz-gallery-sync-plugin/{w.name}" for w in (w1, w2)]
    for link, wheel in zip(project, (w1, w2), strict=True):
        assert link["href"].endswith(f"#sha256={pub.sha256_of(wheel)}")
        assert link["data-requires-python"] == ">=3.11"
        assert (root / "releases" / "photoz-gallery-sync-plugin" / wheel.name).read_bytes() == wheel.read_bytes()
    assert [link["href"] for link in links(root / "simple" / "index.html")] == ["photoz-gallery-sync-plugin/"]
    manifest = json.loads((root / "releases" / "photoz-gallery-sync-plugin" / "manifest.json").read_text())
    assert [f["version"] for f in manifest["files"]] == ["1.0.0", "1.0.1"]
    assert not (root / ".publish.lock").exists()
    assert {p.parent.name for p in root.rglob("*")} <= {"python", "simple", "releases", "photoz-gallery-sync-plugin"}


def test_republishing_identical_file_is_a_noop(tmp_path, repo):
    remote, _ = repo
    wheel = make_wheel(tmp_path, "1.0.0")
    pub.publish(remote, wheel)
    assert pub.publish(remote, wheel) == "already published"


def test_never_overwrites_a_published_version(tmp_path, repo):
    remote, root = repo
    pub.publish(remote, make_wheel(tmp_path, "1.0.0", b"original"))
    index_before = (root / "simple" / "photoz-gallery-sync-plugin" / "index.html").read_text()
    other = tmp_path / "other"
    other.mkdir()
    with pytest.raises(pub.PublishError, match="immutable"):
        pub.publish(remote, make_wheel(other, "1.0.0", b"tampered"))
    assert (root / "simple" / "photoz-gallery-sync-plugin" / "index.html").read_text() == index_before
    assert not (root / ".publish.lock").exists()


def test_concurrent_publish_is_rejected_without_changes(tmp_path, repo):
    remote, root = repo
    (root / ".publish.lock").mkdir(parents=True)
    with pytest.raises(pub.PublishError, match="another publish"):
        pub.publish(remote, make_wheel(tmp_path, "1.0.0"))
    assert not (root / "simple").exists()
    assert (root / ".publish.lock").exists()  # the other publisher's lock is left alone


def test_refuses_to_rebuild_index_when_manifest_is_missing(tmp_path, repo):
    remote, root = repo
    pub.publish(remote, make_wheel(tmp_path, "1.0.0"))
    (root / "releases" / "photoz-gallery-sync-plugin" / "manifest.json").unlink()
    with pytest.raises(pub.PublishError, match="manifest"):
        pub.publish(remote, make_wheel(tmp_path, "1.0.1"))


def test_unrelated_projects_and_files_are_untouched(tmp_path, repo):
    remote, root = repo
    (root / "simple" / "other-project").mkdir(parents=True)
    (root / "simple" / "other-project" / "index.html").write_text("keep")
    (root.parent / "index.html").write_text("site home")
    (root.parent / "npm").mkdir()
    pub.publish(remote, make_wheel(tmp_path, "1.0.0"))
    assert (root / "simple" / "other-project" / "index.html").read_text() == "keep"
    assert (root.parent / "index.html").read_text() == "site home"
    assert [link["href"] for link in links(root / "simple" / "index.html")] == ["other-project/", "photoz-gallery-sync-plugin/"]


def test_rejects_non_pure_python_wheels(tmp_path, repo):
    remote, _ = repo
    bad = tmp_path / "photoz_gallery_sync_plugin-1.0.0-cp313-cp313-linux_aarch64.whl"
    shutil.copy(make_wheel(tmp_path, "1.0.0"), bad)
    with pytest.raises(pub.PublishError, match="pure-Python"):
        pub.publish(remote, bad)


def test_only_final_versions_are_published_by_default(tmp_path, repo):
    remote, root = repo
    for version in ("1.1.0.dev3+feature.x", "1.1.0rc4", "0.0.0+local"):
        with pytest.raises(pub.PublishError, match="not publishable"):
            pub.publish(remote, make_wheel(tmp_path, version))
    assert not (root / "releases").exists()


def test_prereleases_are_published_only_when_allowed_and_never_local_builds(tmp_path, repo):
    remote, root = repo
    for version in ("1.1.0.dev3+feature.x", "1.1.0rc4", "1.1.0"):
        assert pub.publish(remote, make_wheel(tmp_path, version), policy="prerelease") == "published"
    for version in ("0.0.0+local", "1.1.0+local", "1.1.0.dev3", "1.1.0a1"):
        with pytest.raises(pub.PublishError, match="not publishable"):
            pub.publish(remote, make_wheel(tmp_path, version), policy="prerelease")
    hrefs = [link["href"].split("#")[0].rsplit("/", 1)[1] for link in links(root / "simple" / "photoz-gallery-sync-plugin" / "index.html")]
    assert len(hrefs) == 3
