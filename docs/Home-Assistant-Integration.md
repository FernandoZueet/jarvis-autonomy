# Home Assistant integration

**Development branch, not released.** This phase targets Home Assistant
2026.12 or newer. The status bridge remains protocol 1. Update both components to 0.7.0 for scheduled prompts and native actions. The version floor is a target, not a verified support
matrix. Home Assistant OS and HACS installation tests are required before
merging this implementation to main.

## App bridge

The optional internal bridge is disabled by default. It provides only one
read-only endpoint, GET /api/v1/bridge/status, with an explicit Bearer token.
It does not expose an admin API, run tasks, accept MCP connections, or grant
access to Home Assistant itself.

Generate a high-entropy token on your computer:

```sh
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
```

In the Jarvis Autonomy app Configuration tab, set bridge_token to this value,
save the configuration, and restart the app. Keep the token private; do not
paste it into a GitHub issue, commit, or chat message. A blank option disables
the bridge. The Supervisor configuration and Home Assistant config entries
store the token, so protect their backups.

The current adapter uses the Supervisor internal network hostname. For a locally
installed development app this is local-jarvis-autonomy; for a repository app
it is usually an eight-character repository ID followed by -jarvis-autonomy.
Find the actual hostname in the app information page. No host port is published.
Both components use HTTP on the internal container network in this phase;
do not publish the internal endpoint through a reverse proxy or outside HA OS.

## Install the development integration manually

On a test Home Assistant instance, copy only
custom_components/jarvis_autonomy from the development branch into the
Home Assistant configuration directory under custom_components. Restart
Home Assistant. In Settings > Devices & services, add Jarvis Autonomy.
Enter the internal hostname and the same token configured in the app.
The flow validates the connection and installation identity before saving it.
Reconfigure or reauthenticate to rotate the token.

The companion integration provides a connectivity binary sensor and
jarvis_autonomy.get_status. Status is refreshed every 60 seconds, using the
shared Home Assistant HTTP session. The sensor becomes off when the connection
fails after setup; configuration failures are handled by the config entry.
Only one integration configuration is supported. The action uses that loaded
entry automatically and returns the last observed status, not a fresh network request.

## Native task actions

See [Native Tasks](Native-Tasks.md) for opt-in task management and conversation
prompt execution with a distinct capability token.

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
