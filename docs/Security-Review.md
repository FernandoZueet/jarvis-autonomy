# Security review (local, limited scope)

This review covers the source and dependency manifests available in this
workspace. It is not an independent audit or a penetration test, and does not
establish production or HACS readiness.

## Findings and operational risks

1. **MCP template authority.** On a new installation, MCP tools and prompt
   execution are enabled by default. An authorized MCP client can create a
   prompt and mark it shared; if prompt rendering is enabled, it can render that
   template against Home Assistant state. Home Assistant's template timeout
   check is not an authorization sandbox. Restrict client access, and disable
   `prompts_create` or `prompts_render` when clients are not trusted to author
   and render templates. See [SECURITY.md](../SECURITY.md) and
   [MCP tools](MCP-Tools.md).
2. **Shared panel and agent permissions.** The panel uses an authenticated
   Ingress workspace rather than per-feature RBAC. Selecting a conversation
   agent for a task authorizes it as a destination for scheduled tasks,
   including permitted MCP tasks. Review access to Ingress, MCP clients and the
   agent's own tool permissions. New tasks start enabled.
3. **Release validation remains incomplete.** The integration has not been
   validated in this review on a real Home Assistant OS installation, and the
   integration test suite could not run without Home Assistant dependencies.
   Backup/restore, dependency image scanning and upgrade testing are release
   gates in [Release checklist](Release-Checklist.md).

## Checks performed

- Reviewed Ingress peer and user boundaries, mutation header checks, MCP and
  bridge separation, prompt rendering, ownership checks, and RSS URL handling.
- The RSS fetcher validates DNS answers, pins a public peer, limits response
  sizes, rejects redirects and uses hardened XML parsing. These are observed
  controls, not a guarantee against every SSRF or parser issue.
- `npm audit` reported no known vulnerabilities for the installed frontend
  dependency graph; `pip-audit` reported none for the pinned Python production
  requirements at the time of the review. These checks do not scan the built
  image or prove the absence of vulnerabilities.
- No secret-bearing environment, credential or database files were found in
  the tracked-file name scan. This is not a full secret-history scan.
