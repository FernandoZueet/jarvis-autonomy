# Release readiness

Jarvis Autonomy is currently a development build. The app and companion
integration are versioned together. Do not promote to the default branch until
a real Home Assistant OS installation has been validated.

## Local and CI verification

- Run the Python application tests, Home Assistant integration tests and
  React production build with the pinned dependencies in the repository.
- The HACS and HA validation workflow can be run manually and runs on pull
  requests targeting main. The workflow pins official action commit SHAs.
- Inspect security scanner results for the actual application image and
  transitive dependencies. The dependency versions are pinned, but pinning
  is not a security guarantee.
- Test upgrade from 0.8.0 with a copy of the persistent database.
- Test backup and restore with the app stopped or a SQLite-consistent backup.
- Measure idle/high-load memory, CPU and disk use on the intended HA host.
- Verify MQTT-free internal networking, Supervisor Ingress authentication,
  capability tokens, MCP discovery and tool revocation.
- Verify all new services, sensors, selectors and state-event permissions.
- Verify feeds using known public RSS/Atom URLs. Test rejected private
  URLs, redirects, oversized responses and feed failures.

## Distribution

The HA custom integration lives in `custom_components/jarvis_autonomy`.
The app repository uses `repository.yaml` and `jarvis_autonomy/config.yaml`.
The integration may be installed as a custom repository in HACS when the
repository and branch are available to the user's installation. HACS default
catalog inclusion requires successful validation and the published integration
branding requirements; submit a PR to hacs/default only after the project is
ready for public listing. No fork, catalog submission or public release is
required for development testing.

Before publishing:
- Decide the license and repository visibility with the owner.
- Verify HA version floor and architecture build matrix.
- Add appropriate branding and prepare the catalog PR.
- Publish a versioned GitHub release only after the owner approves production
  validation. Keep the default branch consistent with that release.

References:
- https://hacs.dev/docs/publish/integration/
- https://hacs.dev/docs/publish/include/
- https://www.hacs.dev/docs/publish/action/
