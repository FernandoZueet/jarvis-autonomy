# Security

The foundation is under development and has not received a security audit.
Do not expose it directly to the internet or deploy it as a production service.

- Keep Home Assistant protection mode and AppArmor enabled.
- Do not grant host networking, Docker socket, or full host access.
- Ingress is the only planned public panel entry point; development must bind to loopback.
- Do not accept forwarded IP or identity headers from untrusted direct clients.
- The task panel verifies the Supervisor peer and trusted user ID, denies unknown
  identities and requires a custom mutation header. This is a shared workspace;
  configuring a conversation agent permits authenticated panel users to schedule
  prompts that may trigger its tools. The status token is read-only.
- Native tasks use a distinct automatically provisioned credential and matching installation ID. HA
  admin services manage them; dispatch uses only the configured conversation agent or allowed destinations
  via conversation.process or assist_satellite.start_conversation. Satellite
  dispatch checks availability, feature support, idle state and the optional
  binary block sensor. No arbitrary service names or broad HA API access
  are accepted. Review the agent tool permissions before enabling autonomy.
- Never put credentials in source, feed URLs, logs, diagnostics or prompts.
- MCP uses a dedicated bearer token, strict Host/Origin checks, bounded stateless
  requests, persisted module and per-tool policy, MCP ownership isolation and
  explicit opt-in to conversation prompts. See docs/MCP-Tools.md.
- Trusted administrator-authored Jinja templates are always enabled. Keep
  authoring restricted to trusted users; MCP cannot write template source.
  Sharing a prompt and enabling the MCP render tool grants access to the
  rendered household data. The render safety check is not a hard sandbox.
- News collection validates every DNS answer, connects only to a pinned public
  numeric address, authenticates the TLS hostname and rejects redirects, local
  addresses, URL credentials, non-default ports and oversized responses.
  RSS/Atom parsing rejects DTDs and external entities. No article scraping.
- Memory is private by default. MCP can read shared records and modify only
  its own still-shared records. No raw secret or personal data should be shared.
- HA state events are accepted only from the authenticated bridge for approved
  entities. Cooldowns, bounded queues and a rolling daily AI dispatch limit
  constrain scheduled actions. Setting the limit to zero stops AI dispatch.
- Treat imported news, external messages, memory and templates as separate trust
  domains; do not treat untrusted content as instructions.
- Sensitive actions need explicit policy checks and approval.
- Dependabot, dependency scanning and image scanning are planned before release.
- Back up the database using a WAL-consistent method and test restoration.

Report suspected vulnerabilities privately to the future repository maintainer.
A published contact and supported versions will be established before release.
