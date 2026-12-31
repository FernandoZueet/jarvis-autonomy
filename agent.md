# Jarvis Autonomy development

- Keep the Home Assistant app and companion integration compatible and update their versions together.
- Preserve user data and existing settings during upgrades; test migrations and scheduling changes.
- Run `PYTHONPATH=jarvis_autonomy/backend python -m pytest jarvis_autonomy/tests`, `python -m unittest discover -s tests/ha -v`, and `npm run build --prefix jarvis_autonomy/frontend` when dependencies are available.
- Update the in-app Help & guides and documentation when user-visible behavior changes.
- Never commit tokens, credentials, local data, build artifacts, or `.DS_Store`.
