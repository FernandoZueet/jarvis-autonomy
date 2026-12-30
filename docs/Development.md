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

## Home Assistant packaging

The app metadata and a two-stage Dockerfile are included for local testing;
there is no published image or released HACS integration yet. The panel uses
relative asset URLs for Ingress. Test the app in a non-production Home Assistant
OS machine before installing in a live home. Do not disable protection mode
to work around errors. On startup the container prepares only its private
data directory, then drops privileges before starting the service.

A future public release will use prebuilt amd64 and aarch64 images on GHCR.
The HACS component will be self-contained under custom_components/jarvis_autonomy/
and only that component will be installed through HACS.
