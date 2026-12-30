# Native tasks and approved script execution

App and custom integration 0.5.0 support native task CRUD, manual execution,
history, and scheduling explicitly approved Home Assistant scripts. No
Supervisor Core API token, inbound HA endpoint, extra container or dependency
is required. The optional new task token has a different scope from the
existing read-only status bridge token.

## Enable native actions

1. Update the app and the custom integration to 0.5.0. Restart Home Assistant
   after updating the integration. Existing database and configuration entries
   are preserved.
2. On a trusted local machine, generate a new token:

   ```sh
   python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
   ```

3. Set `task_token` in the app Configuration tab and restart the app. It must
   differ from `bridge_token`. Keep both tokens private.
4. In Settings > Devices & services > Jarvis Autonomy, open Configure
   (integration options). Enter the same task token. Select only the exact
   script entities that Jarvis may invoke. Save to reload the integration.
   Leave the script list empty for native test tasks only.

Do not approve scripts that can perform uncontrolled or sensitive actions.
Script behavior is determined by the administrator's own HA configuration.

## Actions

Select your loaded Jarvis Autonomy configuration in each action. Creation
returns the task ID when response data is requested; tasks start disabled.
The schedule format matches the panel API.

| Action | Purpose |
| --- | --- |
| jarvis_autonomy.create_task | Create a disabled task; optional approved script |
| jarvis_autonomy.update_task | Update the definition; action type cannot change |
| jarvis_autonomy.set_task_enabled | Enable or disable |
| jarvis_autonomy.delete_task | Delete task and execution history |
| jarvis_autonomy.run_task | Execute an enabled task manually |
| jarvis_autonomy.get_task | Retrieve a task |
| jarvis_autonomy.list_tasks | List tasks with pagination |
| jarvis_autonomy.get_task_runs | Retrieve execution history |
| jarvis_autonomy.get_status | Existing read-only connectivity status |

Example in Developer Tools > Actions (select the actual configuration entry
in the UI; replace the placeholders and use your own harmless test script):

```yaml
action: jarvis_autonomy.create_task
data:
  config_entry_id: YOUR_CONFIG_ENTRY_ID
  name: Test scheduled script
  script: script.jarvis_test
  schedule:
    kind: interval
    seconds: 60
  misfire: skip
```

Use the returned `id` with `jarvis_autonomy.set_task_enabled` and
`enabled: true`. Then use `jarvis_autonomy.run_task` to test immediately, or
wait for the scheduled execution. View results using `get_task_runs` or the
React panel and disable the task after testing. Omit `script` to create a
side-effect-free record-only task. Cron and one-time schedules also work.
The panel can read real task history, but creation and mutation of script
tasks are intentionally restricted to native actions in this phase.

## Execution policy

- The app exposes the same application service through a separate authenticated
  internal native API. It requires a distinct task token and matching instance ID.
  The read-only bridge token cannot access it. The task token is a privileged
  capability for scheduling approved scripts; never share or expose it.
- HA registers the native actions with its admin service helper. Trusted HA
  automations without a user context follow Home Assistant's native rules.
  The app audits the integration as a service principal, not the original HA user.
- Only a fixed script handler is supported. The integration validates the
  selected script entity against its administrator-configured allowlist and
  checks availability and deadline immediately before invocation. No arbitrary
  services or script variables can be passed.
- When scripts are approved, one integration background worker polls every
  five seconds. A handoff is delivered at most once and expires after 60 seconds.
  Scripts are called directly with blocking completion and a maximum 45-second
  wait. The actual script can outlive a timeout or cancellation. A lost result,
  restart or timeout does not cause automatic replay of that occurrence.
- To revoke permission, remove a script from integration options or clear the
  task token on the app and restart it. Disable or delete unwanted scheduled
  tasks explicitly. Changes prevent future execution, not necessarily actions
  already started. An enabled recurring task can fail again on its next schedule.
- The existing panel test worker remains available when native access is disabled.

Native routes: the CRUD paths in [Task Scheduler](Task-Scheduler.md) are
mirrored under `/api/v1/bridge/tasks`. The integration consumes
`POST /api/v1/bridge/dispatch/next` and acknowledges
`POST /api/v1/bridge/dispatch/{run_id}/result`. Both require the task token
and `X-Jarvis-Instance` header. No public ports or CORS are added.

Tested in unit/integration tests against real Home Assistant 2026.12 classes
and a simulated internal bridge. Live HA OS installation, the user's actual
scripts, and resource measurement remain runtime validation steps.

References:
- https://contributors.home-assistant.io/core/integrations/actions/
- https://contributors.home-assistant.io/core/integrations/options-flow/
