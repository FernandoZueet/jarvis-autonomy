# Home Assistant integration

**Development branch, not released.** This phase targets Home Assistant
2026.12 or newer. The status bridge remains protocol 1. Update both components to 0.12.0. The version floor is a target, not a verified support
matrix. Home Assistant OS and HACS installation tests are required before
merging this implementation to main.

## Connect the app and integration

Update both components to 0.12.0. Start the app and confirm its discovery in
Settings > Devices & services. For manual development installation, copy
only `custom_components/jarvis_autonomy` to the HA configuration directory,
restart HA and select Add integration > Jarvis Autonomy.

The app generates three distinct persistent credentials and sends the
bridge credentials only through authenticated Supervisor discovery. No
manual token or hostname entry is needed. The integration verifies the
installation identity and internal hostname. Existing entries refresh the
credentials when reloaded and migrate previous non-secret options once.
If discovery is delayed, restart the app and reload the integration. The
integration uses Home Assistant's authenticated Supervisor transport, with a
typed-client fallback.

### Home Assistant Container (standalone)

Without Supervisor, Add integration > Jarvis Autonomy opens manual setup.
Provide the Jarvis container's HTTP(S) origin (for example,
`http://jarvis-autonomy:8099` on a shared Docker network) and one
Jarvis integration token configured as `JARVIS_TASK_TOKEN`. Generate it with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
This is an application-specific credential, not a Home Assistant access token.
Use a protected environment file, set `JARVIS_MODE=development` for a standalone Jarvis container, and persist `/data/jarvis`. The same token authenticates status and native actions and is validated during setup. Older read-only status credentials remain supported. Use HTTPS for connections outside a trusted
private network. Do not expose the native HTTP API publicly.

Standalone native API access does not replace Supervisor Ingress
authentication for the panel; the existing panel access boundary is unchanged.
The manual entry never queries Supervisor on reload.

No host port is published. Do not expose the internal HTTP endpoint or
credentials. Protect HA and app backups. In Settings, select destinations
and triggers; see [Settings](Settings.md). Connectivity and aggregate
statistics refresh every 60 seconds. Native services use the single loaded entry.

## HACS

The custom integration folder, manifest and hacs.json are now present on develop.
Do not install from the default branch until the changes have been reviewed,
runtime-tested and merged. HACS/Brands validation and catalog submission are
separate release gates. No GitHub release is published by this phase.

References:
- https://contributors.home-assistant.io/apps/guides/communication/
- https://contributors.home-assistant.io/core/integrations/config-flow/
- https://contributors.home-assistant.io/core/integrations/reauth-reconfigure/
- https://contributors.home-assistant.io/core/integrations/fetching-data/
- https://contributors.home-assistant.io/core/integrations/actions/
- https://hacs.dev/docs/publish/integration/

Discovery prefers the authenticated Supervisor Unix socket when supplied and supports the legacy internal TCP API using the app-scoped credential. Publication retries briefly during startup. The app logs show the discovery service name, success, or sanitized failure status; no connection credentials are logged.
