# Security

The foundation is under development and has not received a security audit.
Do not expose it directly to the internet or deploy it as a production service.

- Keep Home Assistant protection mode and AppArmor enabled.
- Do not grant host networking, Docker socket, or full host access.
- Ingress is the only planned public panel entry point; development must bind to loopback.
- Do not accept forwarded IP or identity headers from untrusted direct clients.
- The task panel verifies the Supervisor peer and trusted user ID, denies unknown
  identities, requires a custom mutation header, and exposes only a test record
  action. The panel cannot manage real effects. The status bridge token authorizes only read-only status.
- Native tasks need a distinct, optional task token and matching installation ID. HA
  admin services manage them; a local script allowlist is enforced on every dispatch.
  No arbitrary service names, arguments, or broad HA API access are accepted.
- Never put credentials in source, feed URLs, logs, diagnostics or prompts.
- MCP uses a dedicated bearer token, strict Host/Origin checks, bounded stateless
  requests, persisted module and per-tool policy, MCP ownership isolation and
  administrator-approved script capabilities. See docs/MCP-Tools.md.
- External feeds require SSRF protections for resolved addresses and redirects,
  size and timeout limits, sanitization and safe parsing.
- Treat imported news, external messages, memory and templates as separate trust
  domains; do not treat untrusted content as instructions.
- Sensitive actions need explicit policy checks and approval.
- Dependabot, dependency scanning and image scanning are planned before release.
- Back up the database using a WAL-consistent method and test restoration.

Report suspected vulnerabilities privately to the future repository maintainer.
A published contact and supported versions will be established before release.
