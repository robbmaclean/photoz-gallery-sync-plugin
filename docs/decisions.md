# Decision log

Short records of decisions that are not obvious from the code. Newest last.

### D1 — Name and layout (updated by D16)
Project, repository and distribution: `photoz-gallery-sync-plugin` (GitHub owner `robbmaclean`). photobooth-app v9
imports the module named by the entry point, instantiates `<module>.title().replace("_", "")` and registers the
plugin under the module's dotted name; the Admin Center shows the last segment as the configuration tab. So the import
package is `photoz_gallery_sync_plugin`, the entry module `photoz_gallery_sync` (tab "Photoz Gallery Sync") and the
class `PhotozGallerySync`. The entry module selects the implementation per photobooth-app version.

### D2 — Hook implementations live in the version-specific layer
pluggy matches hook implementations by method/argument names, so hook signatures are version specific.
`photobooth_v9_plugin.py` contains the thin hookimpl class; the core engine receives plain `Path`/`str` values.

### D3 — Lazy upstream imports
The plugin module is imported while `photobooth.plugins` is still loading; importing `photobooth.container`
at that time is circular. The v9 adapter imports upstream modules inside methods.

### D4 — Snapshots: copy processed, hard-link originals
v9 `encode()` overwrites the processed file in place, so revisions must be copied synchronously in the
hook (local disk I/O only). Camera originals are written once by rename and never modified, so a hard link
is free and protects against app deletion and bulk clear. Copy is the fallback if linking fails.

### D5 — Never mislabel a revision
After copying, the engine re-reads the revision. If it changed, the copy may contain newer content and is
discarded; a `revision_gaps` row records the loss. Preferring a gap over a mislabeled revision follows the
plan ("snapshots cannot silently become associated with the wrong revision").

### D6 — Missing rows are not deletions
A media item that disappears without the plugin seeing an intentional deletion (bulk clear, crash between
upstream DB delete and hook, manual removal) is marked `missing`. Pending uploads continue from snapshots and
no tombstone is sent. Losing a deletion is recoverable (delete in the gallery); losing a photo is not.

### D7 — Share-token registration rides on uploads (supersedes the late registration endpoint)
The shared contract (`photoz/contracts/gallerysync-v1.openapi.yaml`) has no registration endpoint: a token works once
an upload of its item carried `photo_share_token_hash`, and the acknowledgment reports `share_token.status`. The
earlier plugin-only `PUT /media/{id}/share-token` never existed in the gallery, so collage QR codes (the collage has no
camera original, and its only upload usually finishes before the kiosk asks for the QR code) were never registered.
Now: the token of every gallery-visible item is created when the item is added, before its first upload is queued;
a token created after all files were archived is sent with an exact retry (`200 duplicate`) of an archived file read
from the unchanged local copy. A hash is only sent with its own item's uploads because the gallery rejects a hash
already bound to another item. Revoked/rejected stay terminal locally.

### D8 — Retention ordering without trusting time
Removal order uses a monotonically increasing archive sequence, not timestamps. The grace period requires a
synchronized clock both at archive time and now; disk-pressure removal does not depend on time at all.

### D9 — Requests over urllib
`requests` is already a photobooth-app dependency (no new install) and makes multipart uploads simple.

### D10 — Single worker thread
Uploads run one at a time on one thread (bounded concurrency = 1). Simplest reliable option on a Pi 4 over
event Wi-Fi; per-file backoff keeps a failing file from blocking others.

### D11 — Upstream warning filter
v9's `PathType` lacks `cache_ok`, so our read-only path queries trigger a SQLAlchemy warning. The v9 adapter
adds a filter for that exact message only.

### D12 — Don't change photobooth-app settings
The plugin reports (logs + Admin Center stats) photobooth-app settings that conflict with its guarantees,
such as `share.check_link_connection`, but never changes them.

### D13 — Unverified 9.x versions
Only versions in `VERIFIED_VERSIONS` run by default. Other 9.x releases require
`advanced.allow_unverified_photobooth_version`. Other majors get the inert plugin (no hooks). *Superseded by D23.*

### D14 — Identify plugin-initiated deletions by in-flight identifier
upstream calls the deletion hook synchronously inside `delete_item`, so the plugin marks an identifier as
"being deleted by the plugin" only for the duration of its own call. A pending deletion row is not enough:
a guest deleting a photo while a retention operation is waiting must still produce a tombstone.

### D15 — Retention re-verifies content, not just revision numbers
The filter router overwrites the processed file before committing the new revision, so revision equality
alone cannot prove the local file is archived. Retention re-hashes the file right before each deletion.

### D16 — Wheel + native entry point instead of a ./plugins/ directory install
Addendum 1 asked for standard packaging. photobooth-app 9.2.2 loads installed plugins from the entry point group
`photobooth11` (not `photobooth.plugins` as newer docs say), verified in the installed package. The import package
was renamed from `photoz_gallery_sync` to `photoz_gallery_sync_plugin` to match the preferred name and so an old
directory install can never shadow the installed package. The persisted config file name
(`plugin_photoz_gallery_sync.json`) and state directory (`photoz-gallery-sync/`) were kept: they are data, not code.
The name stays `photoz-...` (owner decision) although the addendum spells it `photos-...`.

### D17 — State schema versioning with a reader floor
`meta.schema_version` is the version that wrote the database; `meta.min_reader_version` is the oldest schema
version that can still use it. Additive migrations keep the floor so rollbacks work; incompatible ones raise it and
older releases refuse to open the state (`StateVersionError`) without modifying it. A SQLite backup is taken before
each migration. The schema version is never lowered.

### D18 — Install with `--isolated --no-index --find-links=<project page>`, not `--index-url`
Raspberry Pi OS configures an extra index (piwheels) in `/etc/pip.conf`. We reproduced in the dev container that
`pipx inject … --index-url <ours>` with such an extra index silently changes photobooth-app (9.2.1 → 9.2.2) to satisfy
the plugin's pin. `--no-index` disables every index from command line, config and environment; `--isolated` ignores
`PIP_*` variables and user config; `--find-links` points at our project page only. The plugin's only dependency is
photobooth-app, which is never available from that page, so pip can only succeed when the installed photobooth-app
already satisfies the requirement and can never modify photobooth-app or its dependencies. (The requirement was
first an exact pin and is now the major version, D23.)

### D19 — `pipx uninject --leave-deps`
pipx 1.7 `uninject` also removes the injected package's dependencies, which here is photobooth-app itself (verified).
The documented uninstall therefore always uses `--leave-deps`. Recovery: `pipx install --force photobooth-app==<previous version>`
(verified to keep injected packages).

### D20 — Static index published over SSH with a manifest (trigger updated by D24)
The DreamHost repository is static files under `<site>/python/`: per-project `releases/<project>/` (immutable wheels +
`manifest.json`) and PEP 503 `simple/` pages with `#sha256=` and `data-requires-python`. The publisher takes a
directory lock, uploads to a temporary name, verifies the hash on the server, links it into place without overwrite
(`ln`), then rewrites manifest and indexes via atomic rename. The manifest (not HTML parsing) is the source for the
index; a missing manifest with existing wheels stops publishing. Integrity beyond transport: SHA256SUMS on the
GitHub Release and, for public repositories, GitHub build provenance attestations.

### D21 — Docker for development only
Development, tests, builds and CI run in a Debian Trixie container with Debian's Python 3.13 and pipx, matching the
Pi. The production Pi never uses Docker. The package lifecycle test uses the real pipx and a locally served index
created by the real publisher, so the operator commands in the README are exercised verbatim.

### D22 — Duplicate registration (updated)
Copies under other names than the installed module (e.g. legacy `./plugins/photoz_gallery_sync`) are detected at
`start` and the plugin disables itself with a clear status. A copy named `./plugins/photoz_gallery_sync_plugin` is no
longer handled: since the entry module became `photoz_gallery_sync` (D1), photobooth-app's unguarded import of
`photoz_gallery_sync_plugin.photoz_gallery_sync_plugin` fails and photobooth-app does not start. The owner chose
manual cleanup of the only affected booth over keeping a compatibility module at the old path forever, which
deliberately drops Addendum 1's "prevent duplicate registration" protection for that one name (documented in the
README and installation troubleshooting). The former `single_instance` guard was removed with it.

### D23 — Require only the photobooth-app major version
Owner requirement: installation must succeed on any release of the supported major. The wheel declares
`photobooth-app>=9,<10` (mirrors `SUPPORTED_MAJORS`). All 9.x releases on PyPI (9.0.0, 9.1.0, 9.2.0, 9.2.1, 9.2.2) were
installed with the built wheel and the plugin registered and started on each. Releases not in `VERIFIED_VERSIONS`
run with a dashboard warning; automatic retention (the only destructive feature) stays off on them unless
`advanced.allow_retention_on_untested_photobooth_version` is enabled, keeping the plan's rule against automatic
deletion when compatibility is uncertain. This replaced `allow_unverified_photobooth_version` (old config key is ignored).
Two safeguards make this safe: hook implementations use only arguments all 9.x releases provide (`get_share_links`
gained `revision` only in 9.2.1 and the plugin does not need it), and `hookimpl_mismatches()` checks the plugin's hook
signatures against the running photobooth-app before registration, registering the inert plugin on a mismatch,
because pluggy would otherwise raise during registration and stop photobooth-app. The adapter's
`compatibility_problems()` still checks database models and services at start.

### D24 — Version from Git (GitVersion + Conventional Commits), every main build is a release
Matches the Photoz gallery repository. GitVersion 7 (`GitVersion.yml`, GitHubFlow, `main` in ContinuousDeployment)
calculates SemVer from the last `vX.Y.Z` tag and Conventional Commits since then. No version is stored in the repo:
hatchling reads the version from `hatch_build.py`, which derives it from the CI variable `APP_VERSION`
("<semVer> (<shortSha>)"), validated strictly. SemVer pre-releases are not valid PEP 440, so `X.Y.Z-label.N` becomes
`X.Y.Z.devN+label` (sorts before the release; local label keeps branches apart). The display version is written to
`_build_info.py` inside the wheel only. Replaced the tag-triggered release (`release.yml`, `tools/check_release_tag.py`):
every push to `main` is released, publishing happens **before** tagging, and the tag is created via the API only after
publishing succeeded. Untagged main commits get the same version as the failed release, so a half-finished release can
never be followed by a different file under the same version: the publisher refuses to overwrite it. Only final
`X.Y.Z` versions are published; branch builds are artifacts only. The first version is `1.0.0` (`next-version`).
The `package-repository` environment is no longer restricted to `v*` tags (see D25).

### D25 — Manual pre-releases from any branch
For testing on the booth before merging, a manual run (*workflow_dispatch*) on a non-`main` branch publishes a
pre-release to the package index. Version: GitVersion's SemVer pre-release cannot be used verbatim (PEP 440 knows only
a/b/rc/dev) and its pre-release number stays the same for every commit on a branch, so the workflow run number is the
build number: `release/*` and `hotfix/*` → `X.Y.ZrcN` (clean release candidates), other branches →
`X.Y.Z.devN+<branch label>` (branch visible in the version). pip ignores pre-releases unless the exact version is
requested, so the normal install/upgrade commands never pick them up, and upgrading later moves to the production
release when it is newer (verified by the package lifecycle test). Pre-releases are not tagged (tags are GitVersion's
version source; branch tags merged into `main` could skew the next release) and not put on GitHub Releases. The
`package-repository` environment therefore has no branch restriction; only collaborators can start manual runs and
pull request runs never reach the publish job. Workflow runs are only cancelled for pull requests, never mid-publish.
The dashboard shows "<package version> (<sha>)".