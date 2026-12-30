# Changelog

## Unreleased

### Added

- `docs/PRIVACY-THREAT-MODEL.md` for [#4](https://github.com/crhy/spacedupdate/issues/4):
  the observer table (publisher, APT origins, Flatpak remote origins, future peers and
  relays, the network itself, holders of a shared file) with the call site that reveals
  each leak, the boundary the code verifies against the boundary no protocol can verify,
  the leakage accepted today, and the consent, bandwidth, metadata and fallback controls
  a peer transport must carry before it is enabled. The model is written; the updater's
  behaviour is unchanged, and the implementation stays blocked behind this document.

### Fixed

- Authenticate once at the first privileged action and keep that credential for
  the whole app run: later refresh/install/system-update calls reuse the cached
  session through sudo -n instead of opening another polkit dialog, and closing
  the window stops the keep-alive so the hold never outlives the app.
- A Flatpak application installed from one remote is now offered when another
  remote of the same installation carries a newer version, so apps installed
  from a per-app remote such as `spacedbazaar-origin` no longer report themselves
  as current while the shared `spaced-github` remote carries a newer build.
- Updates are chosen by comparing the installed version against every enabled
  remote's version per application and branch; equal or older builds are still
  not offered, and unreachable remotes are still reported instead of silently
  returning an empty list.

## 0.2.0 - 2026-09-07

- Refresh APT before checks and report failed sources, including partial
  Flatpak failures; discover runtimes, private remotes, named installations,
  and architecture-qualified native packages.
- Apply full upgrades independently of GitHub, including the signed-in user's
  Flatpaks, and report held/deferred packages instead of claiming all are current.
- Serialize privileged transactions and desktop actions, preserve package
  caches and old kernels, complete pending configuration on retry, and stop
  on download, package, boot-refresh, or Flatpak failures.
- Reject init-system replacement and core desktop removals; selected native
  upgrades use only-upgrade/no-remove and validate package/ref arguments.
- Keep OSTree commit objects during publication and verify repository
  integrity; fail incomplete builds and pin the fallback theme source.
- Add command-fixture, worker, and GTK interaction regression coverage.

## 0.1.6 - 2026-08-27

- Rebuilt the update identity as a brushed-silver and graphite medallion whose
  narrow circular arrows taper to swept points like the Spaced emblem.
- Removed unused access to the user's home directory and the system policy
  service from the Flatpak sandbox.
- Retained only the host bridge required to inspect and apply Spaced Linux and
  Flatpak updates.

## 0.1.5 - 2026-08-27

- Added a dedicated polished silver update icon instead of reusing the generic
  Spaced medallion.
- Use the same update identity in SpacedBazaar, desktop menus, native installs,
  Flatpak exports, and the About dialog.

## 0.1.4 - 2026-08-27

- Add the current OS Release screenshot to AppStream metadata so SpacedBazaar
  can show a real preview before installation.
- Replace the flat update glyph with the canonical silver Spaced emblem at a
  true 512px desktop and software-center size.
- Use that same silver application icon in the About dialog instead of the
  desktop theme's yellow generic updater glyph.

## 0.1.3 - 2026-08-27

### Fixed

- Read the host Spaced Linux release through exactly one Flatpak host bridge,
  so the OS Release tab displays the installed version instead of `Unknown`.

### Added

- Regression coverage for the sandboxed host release-marker command and its
  parsed version.

## 0.1.2 - 2026-08-27

### Fixed

- Export complete AppStream metadata from the Flatpak so SpacedBazaar and
  other stores can index, search, and display Spaced Update from the new
  shared Spaced GitHub repository.

### Added

- Validate the Flatpak application ID and release version directly from the
  exported metainfo in the deterministic test suite.

### Changed

- Adopt an independent semantic version for Spaced Update so application
  releases are clear and no longer confused with Spaced Linux releases.

## 8.26.4.0.2 - 2026-08-15

### Fixed

- The Flatpak build now continues after finding `flatpak` on the host instead
  of returning an empty update list from inside its sandbox.
- Flatpak update discovery now compares normalized refs per installation scope
  and queries remotes independently, so one stale or private remote no longer
  hides updates from every healthy remote.
- Header icon actions now use quiet transparent surfaces with compact
  hover/focus feedback instead of raised square toolbar boxes.
- The About dialog now reports the repository's actual MIT license, and the
  Flatpak documentation accurately describes its required Spaced host helper.

### Added

- Unit coverage for version ordering, APT parsing, native no-Flatpak behavior,
  sandboxed host discovery, per-scope refs, and failed-remote isolation.

### Changed

- Move the Flatpak from the end-of-life GNOME 48 runtime to GNOME 50 and use
  its maintained Python/PyGObject stack instead of bundling a duplicate Python.
- Prefer the native `flatpak-builder` release path when it is available while
  retaining the Builder-app fallback.

## 8.26.4.0.1 - 2026-08-11

### Added

- About button in the header bar showing the Spaced Update version
  (also displayed in the window subtitle).
- The version lives in `VERSION` and `APP_VERSION` in
  `src/spaced-update.py`.

### Changed

- Released as the org.spacedlinux.SpacedUpdate Flatpak (Python 3.13 +
  PyGObject built from source, bundled Spaced themes, flatpak-spawn --host).

## 8.26.3 - 2026-08-10

### Changed

- Rebuilt the GTK interface around a focused Updates / OS Release layout with
  theme-aware cards, clearer status messaging, larger controls, and a single
  primary action.
- Replaced the Progress / CLI mode selector with a polished staged-progress
  view and one collapsed, scrollable Technical details panel.
- Added friendly empty, checking, current, available, success, and error states.
- Improved package rows with update type, human-readable Flatpak names, version
  transitions, precise selection counts, and ellipsized long labels.
- Made repository and release-check failures visible instead of presenting them
  as an up-to-date result.
- Hardened helper modes: reject invalid or empty requests, reject unknown modes,
  and report selected Flatpak failures accurately.

### Fixed

- The OS tab now rereads `/etc/os-release` after a full system update and
  reports the newly installed Spaced Linux release without an app restart.
- A successful APT run no longer claims a release upgrade when the configured
  repository has not delivered the newer `spaced-meta` release marker.
- User Flatpak updates no longer force the interface into a CLI-only view.
- Technical output now has one shared buffer instead of duplicate log panes.
- Scrollbars appear only where content can actually overflow.
