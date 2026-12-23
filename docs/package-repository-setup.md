# Package repository setup (one time): DreamHost + GitHub Actions

This sets up `https://packages.robbmaclean.com/python/` so the [Build and release workflow](../.github/workflows/ci.yml)
can publish wheels there. Do it once. Day-to-day releasing is described in the README
([Publishing a release](../README.md#publishing-a-release)).

> **Status:** written from the implementation and tested only against a local directory and a local HTTP server.
> The SSH publishing step has not yet run against DreamHost. Update this document after the first real publication.

## What you configure vs. what the workflow generates

| You configure manually (once) | Generated and maintained by the workflow |
|---|---|
| DreamHost subdomain `packages.robbmaclean.com` with HTTPS | `python/simple/index.html` |
| A DreamHost SSH user that owns that site | `python/simple/photoz-gallery-sync-plugin/index.html` |
| A dedicated publishing SSH key pair | `python/releases/photoz-gallery-sync-plugin/*.whl` |
| GitHub environment `package-repository` with secrets and variables | `python/releases/photoz-gallery-sync-plugin/manifest.json` |
| (optional) a landing page `index.html` at the site root | temporary `.publish.lock` directory while publishing |

The workflow only ever writes below `<site>/python/`; it never deletes or overwrites a published wheel and never
touches other files on the site (e.g. future `/apt/` or `/npm/` repositories).

## 1. DreamHost

1. **Dedicated user (recommended, least privilege).** Panel → *Users* → add a user, e.g. `pkgpublish`, type
   **SSH** (shell access is required: the publisher runs `mkdir`, `ln`, `mv`, `sha256sum` and uses `scp`).
   Hosting the package site under its own user keeps the publishing key away from the gallery and any other site.
2. **Subdomain.** Panel → *Websites* → add `packages.robbmaclean.com` as a fully hosted site owned by that user.
   Web directory: `/home/pkgpublish/packages.robbmaclean.com` (the default).
3. **HTTPS.** Add the free Let's Encrypt certificate for the subdomain. Pip requires HTTPS here.
4. **Python repository directory.** Nothing to create — the first publication creates `python/`. Optionally put
   your own `index.html` at the site root; the workflow never changes it.
5. Directory listings are not needed (pip uses the generated `index.html` files). DreamHost's Apache serves
   `index.html` for directory URLs and the wheel files as static files.

## 2. Publishing SSH key

On your own computer (any OS with OpenSSH):

```bash
ssh-keygen -t ed25519 -N "" -C "github-actions publish packages.robbmaclean.com" -f photoz-publish-key
```

Add the public key on the server (password login once):

```bash
ssh pkgpublish@packages.robbmaclean.com "mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys" < photoz-publish-key.pub
```

Optional hardening in `~/.ssh/authorized_keys`: prefix the key with
`no-port-forwarding,no-agent-forwarding,no-X11-forwarding,no-pty ` (the workflow needs neither).

## 3. Server identity (known_hosts)

Record the server's host key **and verify it** before trusting it:

```bash
ssh-keyscan -t ed25519 packages.robbmaclean.com > photoz-known-hosts
ssh-keygen -lf photoz-known-hosts                       # fingerprint as seen from your network
```

Compare with the fingerprint the server reports about itself while you are logged in over SSH (or with DreamHost
support's published fingerprint):

```bash
ssh pkgpublish@packages.robbmaclean.com "for f in /etc/ssh/ssh_host_ed25519_key.pub; do ssh-keygen -lf \$f; done"
```

If they match, `photoz-known-hosts` is what the workflow uses. The workflow connects with
`StrictHostKeyChecking=yes`, so a changed server key stops publishing instead of trusting a new host.
DreamHost may move shared hosting to a new machine; then repeat this step.

## 4. GitHub

Repository `robbmaclean/photoz-gallery-sync-plugin` → *Settings → Environments → New environment* `package-repository`:

- **Deployment branches and tags:** *No restriction*. Releases come from `main` and manual pre-releases from any branch
  (*Run workflow*), so the environment must be usable from every branch. Only people with write access can start
  workflow runs, and the workflow never runs the publish job for pull requests (fork pull requests get no secrets
  anyway). Optionally add *Required reviewers* = yourself to approve every publication, including pre-releases.
- Optional: *Required reviewers* = yourself, to approve each publication.
- **Environment secrets**

  | Secret | Value |
  |---|---|
  | `PACKAGES_SSH_PRIVATE_KEY` | contents of `photoz-publish-key` (private key) |
  | `PACKAGES_SSH_KNOWN_HOSTS` | contents of `photoz-known-hosts` |

- **Environment variables**

  | Variable | Example |
  |---|---|
  | `PACKAGES_SSH_HOST` | `packages.robbmaclean.com` (or the DreamHost server name, e.g. `iad1-shared-xx-yy.dreamhost.com`; must match the known_hosts entry) |
  | `PACKAGES_SSH_USER` | `pkgpublish` |
  | `PACKAGES_SSH_PORT` | optional, default `22` |
  | `PACKAGES_PYTHON_ROOT` | `/home/pkgpublish/packages.robbmaclean.com/python` (absolute, must end in `/python`) |
  | `PACKAGES_BASE_URL` | `https://packages.robbmaclean.com/python` |

Then delete the local private key file (keep it only in GitHub). Never commit keys or known_hosts files with
credentials to the repository.

Also check *Settings → Actions → General → Workflow permissions* is "Read repository contents" (the workflow requests
the extra permissions it needs per job; only the `release` job can write, to create the tag and the GitHub Release).
If `main` has branch or tag protection rules, allow GitHub Actions to create `v*` tags.

## 5. First publication

1. Push (or merge) a commit to `main`, or re-run the latest *Build and release* run on `main` (the version stays the
   same until the commit is tagged).
2. Watch *Actions → Build and release*. The `publish` job uploads the wheel, verifies its hash on the server, updates the
   indexes, downloads the wheel back over HTTPS and installs it with pipx in a clean photobooth-app environment.

## 6. Verify the repository

In a browser: `https://packages.robbmaclean.com/python/simple/` and
`https://packages.robbmaclean.com/python/simple/photoz-gallery-sync-plugin/` list the project and its wheels.

With standard tools (any machine with Python, or `docker compose run --rm shell`):

```bash
python3 -m pip download --isolated --no-index --no-deps \
  --find-links https://packages.robbmaclean.com/python/simple/photoz-gallery-sync-plugin/ \
  photoz-gallery-sync-plugin -d /tmp/check
python3 -m pip index versions photoz-gallery-sync-plugin --index-url https://packages.robbmaclean.com/python/simple/
sha256sum /tmp/check/*.whl     # compare with SHA256SUMS on the GitHub Release
```

**Integrity:** the `#sha256=` in the index only protects against corrupted downloads; it comes from the same
server as the file. Independent checks: compare with `SHA256SUMS` attached to the GitHub Release, or (public
repository) `gh attestation verify <wheel> --repo robbmaclean/photoz-gallery-sync-plugin`.

## 7. Troubleshooting publishing

| Symptom in the `publish` job | Cause / fix |
|---|---|
| Warning "publishing is not configured" | A variable or secret above is missing in the `package-repository` environment. The release is on GitHub only; re-run the job after fixing. |
| `Host key verification failed` | Server key changed or `PACKAGES_SSH_HOST` differs from the known_hosts host name. Redo step 3. |
| `Permission denied (publickey)` | Public key not in `~/.ssh/authorized_keys` of `PACKAGES_SSH_USER`, or wrong permissions (700/600). |
| `.publish.lock exists` | A publish is running or one crashed. If no workflow is running, remove it: `ssh pkgpublish@… rmdir ~/packages.robbmaclean.com/python/.publish.lock`, then re-run. |
| `already published with different content` | A wheel with that version exists with other bytes. Usually a previous release published but could not tag its commit, so the next commit got the same version. Check that `vX.Y.Z` exists on the commit that was published; if not, create it there (`git tag vX.Y.Z <sha> && git push origin vX.Y.Z` — the only case for a manual tag) and re-run. Versions are immutable. |
| `contains wheels but no manifest.json` | Someone removed the manifest; restore it from a backup (it lists filename, sha256 and size of each wheel) rather than regenerating blindly. |
| Hash check after download fails | Caching proxy/CDN or a partial upload; investigate before telling anyone to install. |
| `pip download` 404 | Subdomain web directory differs from `PACKAGES_PYTHON_ROOT`, or HTTPS not active. |

Re-running a failed `publish` or `release` job is safe: identical files are recognized, the indexes are regenerated,
an existing tag on the same commit and an existing GitHub Release are left alone.
