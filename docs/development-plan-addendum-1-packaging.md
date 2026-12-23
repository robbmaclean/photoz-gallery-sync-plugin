# Development plan addendum 1 — development, packaging, distribution and documentation

> Saved verbatim (only email link-protection wrappers were removed from URLs). It supersedes the development
> environment, packaging, installation and distribution parts of [original-development-plan.md](original-development-plan.md).
>
> Decisions made while implementing it (see [decisions.md](decisions.md)):
> - The owner confirmed the name **photoz-gallery-sync-plugin** (with a *z*, matching the Photoz gallery) instead of the
>   `photos-...` spelling below; the import package is `photoz_gallery_sync_plugin`. The GitHub owner is `robbmaclean`.
> - The illustrative `--index-url` pipx commands below were replaced by `--pip-args="--isolated --no-index --find-links=..."`
>   because testing showed the `--index-url` form lets Raspberry Pi OS's `/etc/pip.conf` extra index silently replace
>   photobooth-app (D18). `pipx uninject` needs `--leave-deps`, otherwise it uninstalls photobooth-app (D19).

---

# GallerySync — Development, Packaging, Distribution and Documentation Refinements

Please incorporate the following requirements into the ongoing development of the photos-gallery-sync-plugin project.

These requirements supersede the corresponding development environment, packaging, installation and distribution decisions in the original development plan and previous addenda.

All other previously agreed functional and architectural requirements remain in effect.

Review the implementation completed so far and make appropriate adjustments without unnecessarily discarding existing work.

Update the custom Copilot agent, repository instructions, README, development plan and relevant architecture documentation to reflect these decisions.

## 1. Project naming

The agreed project name is:

    photos-gallery-sync-plugin

Use this name consistently for:

- The Git repository.
- The Python package distribution.
- Published package artifacts.
- The Python package repository entry.
- Installation and upgrade documentation.
- GitHub Actions build and release workflows.

The preferred Python import package name, where appropriate, is:

    photos_gallery_sync_plugin

Do not unnecessarily refactor an already established internal module structure solely to match the distribution name.

Continue following photobooth-app's actual plugin discovery and class naming requirements.

## 2. Root README.md and documentation

Create and maintain a well-organized README.md in the root of the repository.

The README should be the primary entry point for someone who wants to understand, develop, build, publish, install, upgrade or use this project.

Keep it concise, practical and easy to navigate.

Do not bury frequently needed commands in lengthy architecture explanations or separate documentation files.

Near the top of the README, include the following sections.

### About the project

Provide a brief explanation of:

- What the plugin does.
- Why it exists.
- How it integrates with photobooth-app.
- How it communicates with the online Photoz gallery.
- Its primary features.
- The currently supported photobooth-app versions.
- Its support for completely offline photo booth operation.

Include relevant project links and GitHub Actions build status badges where appropriate.

### Raspberry Pi installation and usage

Place this section near the top of the README so that installing or maintaining the plugin does not require reading through development or architecture documentation.

Include:

- Prerequisites.
- Supported Raspberry Pi OS and Python environments.
- Supported photobooth-app versions.
- The self-hosted package repository URL.
- Exact copy-and-paste installation commands.
- Exact upgrade commands.
- Commands for installing a specific version.
- Commands for rolling back to an earlier compatible version.
- Uninstallation commands.
- The command for restarting photobooth-app.
- Basic instructions for enabling and configuring the plugin through the Admin Center.
- A brief explanation of what happens to persistent plugin data during upgrades and uninstallation.
- Links to detailed troubleshooting and migration documentation.

Make these instructions straightforward enough that someone maintaining a photo booth can quickly find the necessary command without understanding the internal architecture of the plugin.

### Local development quick start

Place this section near the top of the README.

Explain that Docker and Docker Compose are the only required local development tools beyond Git and an editor.

Include actual working commands for:

- Cloning the repository.
- Building the development environment.
- Running unit tests.
- Running integration tests.
- Running linting and formatting checks.
- Building the distributable Python wheel.
- Locating the generated build artifacts.
- Starting an interactive development shell if useful.

Use short, clear, copy-and-paste command blocks.

The development workflow must work without installing Python, pip or project dependencies directly on the development computer.

Support both Windows and macOS.

### Publishing a release

Place this section near the top of the README, alongside the installation and development instructions.

Explain:

- How package versions are managed.
- What triggers the GitHub Actions release workflow.
- How to publish a new stable release.
- The exact Git commands or GitHub UI steps necessary to initiate a release.
- Where the resulting wheel is available in GitHub Releases.
- Where the package is published in our self-hosted Python package repository.
- How to verify that a release was published successfully.
- How previous versions remain available for rollback.

Make it clear that publishing a release does not automatically upgrade any installed photo booth.

Link to separate hosting and deployment configuration documentation for the one-time setup of DreamHost, SSH credentials and GitHub Actions secrets.

Once the publishing workflow is configured, the ordinary release process should be simple and should not require manually uploading files or editing package indexes.

### Remaining README sections

After the quick-start sections, include concise information about:

- Plugin configuration.
- Major features.
- Supported versions and compatibility policy.
- Project architecture.
- Testing strategy.
- Troubleshooting.
- Development documentation.
- Migration from Rclone.
- License information, if applicable.

Link to more detailed documents rather than duplicating extensive technical specifications in the README.

Maintain a table of contents if it improves navigation.

### Detailed documentation

Keep detailed documentation in an appropriately organized docs/ directory.

Include or maintain documentation covering:

- The original development plan.
- Subsequent development-plan addenda.
- Architecture and important design decisions.
- The shared gallery REST API contract.
- Photobooth-app version compatibility.
- DreamHost package repository setup.
- GitHub Actions publishing configuration.
- Migration from Rclone.
- Installation troubleshooting.
- Recovery and rollback procedures.
- Hardware-specific integration testing.
- Implementation status and known limitations.

Use descriptive filenames and link to these documents from the README.

### Documentation accuracy

Treat the README as maintained project documentation, not a one-time deliverable.

Whenever development commands, installation commands, package names, release procedures or supported versions change, update the README in the same change.

Do not document speculative commands as though they have already been tested.

Clearly identify any instructions that are provisional or require infrastructure that has not yet been configured.

Add these documentation maintenance requirements to the custom Copilot agent and repository instructions.

## 3. Docker-based local development

I want to develop, build and test this project without installing Python, pip, Python build tools or project dependencies directly on my development computer.

Support development on both Windows and macOS using Docker and Docker Compose.

The original requirement to avoid Docker applies to the production Raspberry Pi installation, not the development environment.

The Raspberry Pi must continue running the plugin natively within its existing photobooth-app installation.

Provide:

- A development Dockerfile.
- A Docker Compose configuration.
- Reproducible Python development and testing environments.
- Pinned or appropriately constrained development dependencies.
- Containerized unit tests.
- Containerized integration tests.
- Containerized linting and formatting checks.
- Containerized package builds.
- A VS Code development container configuration if useful.

Target Python 3.13 initially, matching the existing Raspberry Pi environment.

Integration testing should use the actual photobooth-app v9.2.2 package where practical.

Use mocks, simulated capture events and temporary data directories for tests that would otherwise require physical Raspberry Pi hardware, a camera, GPIO hardware or a live gallery server.

Support testing on both ARM64 and x86-64 development computers where practical.

Clearly distinguish hardware-independent automated tests from tests that require a physical Raspberry Pi.

Provide simple development commands conceptually similar to:

    docker compose build
    docker compose run --rm test
    docker compose run --rm lint
    docker compose run --rm build

Choose appropriate service names and tooling consistent with the existing implementation.

Expose generated build artifacts to the host computer through an appropriate bind mount or other straightforward mechanism.

Document the actual tested commands in the Local Development Quick Start section near the top of README.md.

Do not require developers to install Python or pip globally.

## 4. Follow native photobooth-app and Python packaging conventions

I want this plugin to conform to conventional best practices for software intended to extend photobooth-app on Raspberry Pi OS.

Distribute the plugin as a standard Python wheel.

Use a modern pyproject.toml-based Python packaging configuration.

Prefer native installed-package discovery through photobooth-app's supported plugin entry point mechanism.

Important upstream finding:

The official plugin documentation mentions the entry point group `photobooth.plugins`, but the actual photobooth-app v9.2.2 source defines:

    ENTRY_POINT_GROUP = "photobooth11"

Upstream source:

    https://github.com/photobooth-app/photobooth-app/blob/v9.2.2/src/photobooth/plugins/__init__.py

Verify the actual entry point discovery mechanism, expected module naming, plugin class naming, registration behavior and configuration handling using the installed v9.2.2 package.

Do not assume the documentation for a different photobooth-app release applies to v9.2.2.

The original development plan proposed installing the plugin into:

    ~/photobooth-data/plugins/gallerysync/

That directory-based installation is no longer a strict requirement if native wheel-based plugin discovery provides a cleaner solution.

Do not introduce:

- Debian packages.
- A custom package manager.
- A separate production Python environment.
- Globally installed Python dependencies.
- Modifications to the installed photobooth-app source code.

The plugin must be installed into the existing photobooth-app pipx-managed environment.

Prevent duplicate plugin registration if an existing directory-based development installation is present.

Keep persistent application data outside the installed Python package.

Avoid compiled dependencies where practical so that a platform-independent Python wheel can be produced.

Do not introduce unnecessary runtime dependencies.

## 5. Plugin versioning

Use conventional semantic versioning for plugin releases.

Keep these version concepts independent:

- The photos-gallery-sync-plugin package version.
- The supported photobooth-app major version.
- Specifically tested photobooth-app versions.
- The gallery integration REST API version.

Do not confuse the photobooth-app plugin entry point group name with the photobooth-app major version.

The initial supported photobooth-app major version is 9.

The specifically verified target is photobooth-app 9.2.2.

Declare appropriate compatibility constraints in Python package metadata.

Maintain an explicit compatibility policy for tested and supported photobooth-app versions.

Do not assume that all minor or patch versions are compatible simply because their major version matches.

Keep compatibility policy centralized and avoid inconsistent duplicated version checks.

Preserve the existing version-specific adapter architecture.

Document the currently supported versions in README.md.

## 6. Prefer native pipx installation commands

I would prefer to install, upgrade and uninstall the plugin using standard pipx commands rather than maintaining custom shell scripts.

Remove the previous requirement to implement install-gallerysync.sh and gallerysync-update unless testing reveals a compelling technical reason that a custom utility is necessary.

The desired installation experience is approximately:

    pipx inject photobooth-app photos-gallery-sync-plugin --index-url https://packages.robbmaclean.com/python/simple/

The desired upgrade experience is approximately:

    pipx inject --force photobooth-app photos-gallery-sync-plugin --index-url https://packages.robbmaclean.com/python/simple/  --pip-args='--upgrade'

Installing a specific version or rolling back should be approximately:

    pipx inject --force photobooth-app photos-gallery-sync-plugin==1.0.0 --index-url https://packages.robbmaclean.com/python/simple/

Uninstallation should be approximately:

    pipx uninject photobooth-app photos-gallery-sync-plugin

Restarting the application after installation or upgrade should use its existing systemd user service:

    systemctl --user restart photobooth-app

These commands are illustrative.

Validate their actual behavior using the pipx version available on Raspberry Pi OS based on Debian 13 Trixie.

Investigate whether other native pipx commands provide a simpler or more reliable upgrade and rollback experience.

I prefer a one-line installation command, or at most a few simple commands that are easy to type manually.

Do not require operators to download and execute a custom installer script if native package tooling can meet our requirements.

Document the exact tested commands prominently in the Raspberry Pi Installation and Usage section of README.md.

Ordinary installation must not require:

- Root privileges.
- Docker.
- A compiler.
- Python development tools.
- Building the plugin from source.
- Modification of the system Python environment.

Do not automatically enable the plugin or disable Rclone on initial installation.

Preserve the existing safe migration requirements from the original development plan.

## 7. Prerequisite and compatibility enforcement

Declare the supported photobooth-app versions in the wheel's standard Python dependency metadata.

The initial supported major version is 9, with version 9.2.2 being our specifically verified target.

Use an appropriately conservative supported version constraint.

For example, an initial exact dependency may be appropriate:

    photobooth-app==9.2.2

Broaden this constraint only when compatibility testing justifies doing so.

The documented installation and upgrade commands must:

- Fail if the existing photobooth-app environment is missing.
- Fail if photobooth-app is incompatible with the requested plugin version.
- Fail if the Python version is incompatible.
- Avoid automatically installing, upgrading or downgrading photobooth-app.
- Avoid unexpectedly changing photobooth-app's existing dependencies.
- Preserve the current working installation when compatibility validation fails.

Prefer native package dependency resolution and compatibility errors over implementing custom installation logic solely to produce friendlier error messages.

Investigate whether restricting pip to our private package index is sufficient to enforce these guarantees.

Account for existing pip configuration and environment variables that may introduce additional package sources.

If necessary, use more restrictive pip options, such as --no-index combined with --find-links targeting the plugin's own repository page, or other appropriate mechanisms supported by pip and pipx.

Do not disable dependency validation with --no-deps unless a separate reliable compatibility check is performed first.

Do not use installation commands that can silently upgrade or downgrade photobooth-app or replace unrelated dependencies.

Test that an incompatible photobooth-app installation cannot be silently replaced by the package resolver.

Test installation, upgrade, downgrade and uninstallation using the actual built wheel.

If a small explicit prerequisite check is necessary to guarantee safety, prefer that over a custom installer.

Provide a clear explanation in the README of what operators should do if their photobooth-app version is incompatible.

## 8. Runtime compatibility and upgrade safety

Retain compatibility checks at plugin startup.

The plugin must fail safely if photobooth-app is upgraded independently to an incompatible version.

Where possible, ensure incompatibility does not cause the entire photobooth-app application to fail during plugin discovery or startup.

Keep the initial plugin discovery/bootstrap code minimally dependent on version-specific upstream functionality so compatibility checks can happen before incompatible imports or hook registration.

Test unsupported-version behavior using actual upstream installations where practical.

If the upstream plugin loader prevents a completely safe compatibility fallback, document this limitation and provide a reliable recovery/uninstall procedure.

Never discard pending synchronization state because an installed version becomes incompatible.

Do not perform automatic local deletion when compatibility is uncertain.

Account for pipx environment rebuilds and photobooth-app reinstallation.

Preserve the version-independent adapter interface and major-version-specific implementations established in the original development plan.

## 9. Persistent state and package lifecycle

Keep the installed Python package separate from persistent plugin configuration and data.

Continue using appropriate locations within the photobooth working directory for:

- Configuration.
- Device credentials.
- Upload queues.
- Immutable revision snapshots.
- Deletion records.
- QR share tokens.
- Synchronization cursors.
- Archival acknowledgments.
- Other persistent integration state.

Package installation, upgrade and removal must not accidentally delete persistent data.

Implement safe and appropriately versioned state/database migrations.

Ensure upgrades preserve outstanding work.

Account for rollback compatibility when introducing schema changes.

Do not silently reset the synchronization queue or generate new device credentials or photo tokens during upgrades.

Document explicit uninstall and recovery procedures.

Preserve persistent data by default when uninstalling the plugin.

Do not automatically restart photobooth-app during an active capture or event.

Prefer explicit maintenance-time installation and restart procedures.

Do not implement unattended plugin upgrades.

Once installed, the plugin must continue to function offline even when the package repository is unavailable.

## 10. General-purpose self-hosted package repository

I have decided to use the following subdomain:

    https://packages.robbmaclean.com

I want this to be a general-purpose package hosting domain that can accommodate additional software package ecosystems in the future.

Do not assume the entire domain will be dedicated exclusively to Python.

Place our Python package repository under:

    https://packages.robbmaclean.com/python/

The standardized Python Simple Repository API endpoint must be:

    https://packages.robbmaclean.com/python/simple/

The project-specific index must be:

    https://packages.robbmaclean.com/python/simple/photos-gallery-sync-plugin/

Use a directory structure conceptually similar to:

    packages.robbmaclean.com/
        index.html
        python/
            simple/
                index.html
                photos-gallery-sync-plugin/
                    index.html
            releases/
                photos_gallery_sync_plugin-1.0.0-py3-none-any.whl
                photos_gallery_sync_plugin-1.0.1-py3-none-any.whl

The precise release artifact layout may be adjusted to follow Python packaging best practices.

Leave room for future ecosystem-specific repositories, such as:

    /apt/
    /npm/
    /nuget/
    /maven/

Do not implement these other repositories or create unnecessary placeholder directories for them.

The Python repository should be a standard static Simple Repository API implementation.

Official specification:

    https://packaging.python.org/en/latest/specifications/simple-repository-api/

Hosting guidance:

    https://packaging.python.org/en/latest/guides/hosting-your-own-index/

The hosting environment is my existing DreamHost shared hosting account.

I will create the hosted subdomain and enable HTTPS.

Do not introduce:

- A dedicated package repository server.
- A database.
- An additional continuously running application.
- A Docker container on DreamHost.
- An additional hosting subscription.

The publishing workflow should generate and maintain the necessary Python package index files and release directories automatically.

Use immutable versioned package filenames.

Include SHA-256 artifact hashes in the repository index links and release metadata.

Never overwrite a published version with different contents.

Maintain previously published package versions so earlier releases remain available for rollback.

Use the self-hosted package index only for installing this plugin.

Do not unnecessarily change the system-wide Python package index configuration.

Avoid using an unrestricted extra package index alongside public PyPI, which could introduce dependency confusion.

Investigate appropriate release integrity verification, including GitHub artifact provenance or signed release manifests where practical.

Do not imply that downloading a checksum from the same potentially compromised server independently authenticates a package.

Do not automatically publish packages or create external hosting resources until the necessary configuration and credentials have been explicitly provided.

## 11. GitHub Actions continuous integration

Create a GitHub Actions build and testing workflow.

Run CI on pushes and pull requests.

Use the same containerized development/build environment used locally wherever practical.

The CI workflow should:

- Build the development/test environment.
- Run linting and formatting checks.
- Run unit tests.
- Run integration tests.
- Validate the photobooth-app v9.2.2 adapter.
- Validate the package metadata.
- Build the Python wheel.
- Test installation of the actual built wheel into a clean compatible environment.
- Verify native plugin discovery.
- Test missing and unsupported photobooth-app versions.
- Confirm that installation does not silently upgrade or downgrade photobooth-app.
- Confirm that installation does not unexpectedly change existing dependencies.
- Produce downloadable build artifacts.
- Report failures clearly.

Test the actual packaged artifact, not just the source tree.

Where practical, include ARM64 validation using an appropriate runner or emulated environment.

Clearly document what still requires physical Raspberry Pi testing.

Do not require production credentials for ordinary CI builds or pull request testing.

Add an appropriate CI status badge to README.md if useful.

## 12. GitHub Actions release and publishing workflow

Create a separate controlled release/publishing workflow.

Only publish stable packages when I intentionally create a release or appropriate version tag.

Do not publish every development commit to the production package repository.

The release workflow should:

1. Validate the requested release version.
2. Run the required build and test checks.
3. Build the final wheel.
4. Verify installation and native plugin discovery using the actual built wheel.
5. Generate artifact checksums and appropriate release metadata.
6. Attach the immutable wheel and related files to the GitHub Release.
7. Publish the tested wheel to our self-hosted package repository.
8. Update the static Python package indexes.
9. Verify that the published package is retrievable and installable.

Publish the exact artifact that passed release testing rather than rebuilding it separately for distribution.

Publish stable packages to our Python repository at:

    https://packages.robbmaclean.com/python/simple/

Retain GitHub Releases as an alternative distribution and rollback source.

Use secure SFTP/SSH publishing or another appropriate mechanism compatible with DreamHost shared hosting.

Generate standards-compliant repository indexes containing links and SHA-256 artifact hashes.

Preserve previously published releases.

Keep publishing operations scoped to the appropriate Python repository paths.

Do not overwrite or delete unrelated website files or other ecosystem repositories.

Use appropriately restricted GitHub Actions permissions.

Pin third-party workflow actions to reviewed versions or immutable commit hashes.

Store signing and deployment credentials using GitHub Actions secrets or protected deployment environments.

Do not expose deployment credentials to untrusted pull request workflows.

Prefer a dedicated, least-privilege deployment credential restricted to the package website where hosting capabilities permit.

Do not reuse broad production gallery credentials or unnecessarily grant write access to private event photographs.

Verify the deployment server's identity.

Do not delete existing published package versions during deployment.

Upload new release artifacts before publishing updated repository indexes so clients cannot discover an incomplete release.

Use atomic index updates where practical.

Serialize concurrent publishing operations.

Do not automatically upgrade installed plugins on the photo booths.

If hosting credentials or the repository are not configured yet:

- Provide a working release workflow up to artifact generation.
- Provide the necessary publishing implementation.
- Document the remaining one-time setup requirements.
- Clearly identify which parts of publishing have not yet been tested.

Do not falsely report that publishing is operational until it has been verified.

Document the exact release-triggering commands and ordinary publishing workflow in the Publishing a Release section near the top of README.md.

## 13. DreamHost and GitHub hosting setup documentation

Provide a concise, separate setup document explaining exactly what I need to configure in DreamHost and GitHub before the publishing workflow can operate.

Include:

- Required hosted subdomain.
- Web directory expectations.
- HTTPS requirements.
- Required SSH/SFTP access.
- Recommended hosting permissions.
- Required GitHub Actions secrets.
- Required GitHub Actions configuration variables.
- How to establish a dedicated publishing SSH key.
- How to verify the deployment server's identity.
- How to configure the publishing workflow.
- How to perform the first package publication.
- How to verify the generated package indexes.
- How to verify the package repository using standard Python tools.
- How to troubleshoot publishing failures.

Clearly distinguish infrastructure that I must configure manually from resources generated automatically by the workflow.

Do not include real credentials in documentation or source control.

Link to this document from the README's Publishing a Release section.

The README should contain the normal day-to-day publishing commands, while this separate document should contain the more detailed one-time infrastructure configuration instructions.

## 14. Desired operator experience

The eventual workflow should be approximately:

### First-time Raspberry Pi setup

- Install the supported photobooth-app version using its normal installation procedure.
- Install the plugin using the documented native pipx command.
- Restart photobooth-app.
- Configure the plugin through the existing Admin Center.
- Validate synchronization.
- Deliberately transition away from the native Rclone synchronizer.

### Subsequent maintenance

- Run the documented native pipx upgrade command.
- Restart photobooth-app at a safe maintenance opportunity.
- Verify functionality.

### Uninstallation

- Use the documented native pipx uninstall command.
- Restart photobooth-app.
- Preserve persistent plugin data by default.

### Rolling back

- Install a specific earlier compatible release using the documented native pipx command.
- Follow any necessary state migration or rollback instructions.
- Restart photobooth-app.
- Verify functionality.

Keep all frequently needed commands easy to find near the top of README.md.

The photo booth operator should never need to build the plugin from source or understand its internal Python architecture.

Ordinary operation must remain completely independent of the availability of the package repository.

## 15. Additional acceptance criteria

In addition to the existing functional and architectural project requirements, verify that:

### Development

- A developer can build and test the project using Docker and Docker Compose.
- Python does not need to be installed directly on the development computer.
- Development commands are straightforward and documented.
- Containerized builds produce accessible package artifacts.
- Hardware-independent tests can run without a physical Raspberry Pi.

### Packaging

- The Python distribution is named photos-gallery-sync-plugin.
- CI produces an installable Python wheel.
- The actual built wheel works with photobooth-app's native plugin discovery.
- The wheel installs into the existing pipx environment.
- Plugin configuration appears as intended in the Admin Center.
- Normal installation does not require a custom installer script.
- Installation and upgrade commands are short and documented.
- Missing or incompatible photobooth-app installations cause installation failure.
- Installation never silently upgrades or downgrades photobooth-app.
- Installation does not unexpectedly alter existing dependencies.
- Plugin upgrades preserve configuration and all pending synchronization state.
- Plugin uninstallation preserves persistent data by default.
- Rollback behavior is documented and tested.
- Unsupported runtime versions fail safely.
- Duplicate plugin discovery is prevented.

### Publishing

- The package index conforms to the Simple Repository API specification.
- The Python package repository is under /python/ rather than the subdomain root.
- Publishing cannot affect unrelated future ecosystem repositories.
- GitHub Actions produces immutable, tested release artifacts.
- GitHub Releases contains the published wheel and appropriate release metadata.
- The self-hosted package repository receives the same tested artifact.
- Previously published versions remain available for rollback.
- Only intentional releases are published to the stable package index.
- Deployment credentials remain protected.
- Publishing failures do not corrupt existing repository indexes.

### Documentation

- A root README.md exists.
- The README briefly explains the project's purpose.
- Supported photobooth-app versions are easy to find.
- Raspberry Pi installation instructions appear near the top.
- Installation, upgrade, rollback, uninstall and restart commands are easy to find.
- Local development instructions appear near the top.
- Actual Docker-based development and test commands are documented.
- Publishing instructions appear near the top.
- The normal release process includes exact commands or clear GitHub UI steps.
- Detailed infrastructure setup instructions are linked from the README.
- The README accurately reflects tested behavior.
- The original development plan and subsequent refinements are preserved.
- The custom Copilot agent and repository instructions are current.

### Production operation

- Production installation does not require Docker.
- Production installation does not require a compiler or development environment.
- The plugin does not require access to the package repository during ordinary operation.
- Completely offline photo booth operation remains supported.
- Existing synchronization, retention, QR token and intentional deletion requirements remain intact.

## 16. Custom Copilot agent and ongoing documentation maintenance

Update the project's custom Copilot agent and repository-level instructions so future development sessions understand:

- The project is named photos-gallery-sync-plugin.
- The root README.md is the primary project entry point.
- The most frequently needed commands belong near the top of the README.
- README installation, development and publishing instructions must remain accurate as implementation changes.
- Detailed technical documentation belongs in the docs/ directory.
- Docker-based development is mandatory.
- Docker is not required on the production Raspberry Pi.
- Python wheels are the preferred distribution format.
- Native photobooth-app installed-package discovery is preferred.
- The plugin must target the existing pipx environment.
- Standard native pipx installation commands are preferred over custom installers.
- Compatibility validation must happen before installation changes.
- The plugin must never automatically upgrade or downgrade photobooth-app.
- Persistent state must survive package upgrades.
- GitHub Actions owns repeatable testing, building and release packaging.
- Stable releases are distributed through GitHub Releases and our self-hosted Python package repository.
- Our package hosting domain is intended to support multiple ecosystems.
- The Python package index is located at https://packages.robbmaclean.com/python/simple/
- Production updates must be deliberate rather than unattended.
- Completely offline photo booth operation remains a permanent architectural requirement.

Preserve the original development plan and save these refinements as an addendum or integrate them into the maintained plan while retaining an appropriate record of the original requirements.

Keep the custom agent, repository instructions, README, architecture documentation, API contract and implementation status up to date throughout development.

Continue implementing the original functional requirements.

Do not unnecessarily redesign the synchronization, metadata, revision, deletion, QR token or retention architecture as a result of these packaging changes.

If existing implementation decisions conflict with these additional requirements, explain the conflict and make the smallest appropriate architectural adjustment.

Keep the project simple, conventional, reliable and maintainable.