# Development

## Requirements

Python 3.12 and Node.js 24 with npm. A Docker engine and a Home Assistant OS
test instance are required to test the app end-to-end.

From the repository root:

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r jarvis_autonomy/backend/requirements-dev.lock
cd jarvis_autonomy/frontend
npm ci
npm run build
cd ../backend
JARVIS_MODE=development JARVIS_DATA_DIR="$PWD/.local-data" \
JARVIS_STATIC_DIR="$PWD/../frontend/dist" \
uvicorn jarvis_api.main:app --host 127.0.0.1 --port 8099 --no-proxy-headers
```

Open http://127.0.0.1:8099/; do not bind development mode to an external interface.
The application initializes its database automatically.

## Tests

From the repository root:

```sh
PYTHONPATH=jarvis_autonomy/backend python -m pytest jarvis_autonomy/tests
cd jarvis_autonomy/frontend
npm ci
npm run build
```

## Template editor

The Tasks and Prompts forms lazily load the same CodeMirror/Jinja packages
used as the basis of Home Assistant's editor. Entity IDs and display names
come from the existing authenticated metadata catalog, not from browser
access to Home Assistant or direct tokens. The panel sends no entity states
to the editor. A fresh per-document CSP nonce authorizes generated editor
styles without allowing arbitrary inline scripts or styles.

For a browser smoke test, open a new prompt after publishing the HA entity
catalog, type `{{ states('sensor.` or press Ctrl+Space, choose an entity,
complete the template, save and reopen it. Check the developer console for
CSP errors. Also test editing an existing task and restoring a revision.

## Home Assistant packaging

The app metadata and a two-stage Dockerfile are included for local testing;
there is no published image or released HACS integration yet. See [Home Assistant Integration](Home-Assistant-Integration.md) for the development adapter and automatic discovery. The panel uses
relative asset URLs for Ingress. Test the app in a non-production Home Assistant
OS machine before installing in a live home. Do not disable protection mode
to work around errors. On startup the container prepares only its private
data directory, then drops privileges before starting the service.

A future public release will use prebuilt amd64 and aarch64 images on GHCR.
The HACS component will be self-contained under custom_components/jarvis_autonomy/
and only that component will be installed through HACS.

## Integration unit tests

Use a separate Python 3.14 environment for the Home Assistant integration
to avoid mixing Home Assistant core dependencies with the app:

```sh
python3.14 -m venv .venv-ha
. .venv-ha/bin/activate
pip install homeassistant==2026.12.0
python -m unittest discover -s tests/ha -v
```

The tests exercise the real Home Assistant config flow classes with a mocked
bridge transport. A live Home Assistant OS installation and HACS installation
remain required for end-to-end validation.

GitHub Actions runs these app, frontend and integration checks on main and develop. Home Assistant/HACS release validation is a separate gate.


### Panel navigation and appearance

The sidebar groups pages and can be collapsed on desktop. Press Cmd+K (macOS) or Ctrl+K to search page names. Language and light, dark, or system appearance can be selected in the sidebar; these preferences are stored locally in the browser.


### List sorting and prompt pages

Select a sortable column heading to toggle its direction. Task, memory, execution history, and article ordering happens before the API limit is applied; feed and prompt ordering runs on their complete, bounded lists. Prompts display 20 items per page, with sorting and filtering applied first.
