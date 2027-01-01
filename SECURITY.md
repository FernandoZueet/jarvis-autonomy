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
  admin services manage them; scheduled dispatch uses the configured conversation agent or an approved
  conversation destination via `conversation.process`. Legacy satellite and state-change tasks are
  disabled until edited. No arbitrary service names or broad HA API access are accepted.
  Review agent tool permissions before enabling autonomy.
- Never put credentials in source, feed URLs, logs, diagnostics or prompts.
- MCP uses a dedicated bearer token, strict Host/Origin checks, bounded stateless
  requests, persisted module and per-tool policy, MCP ownership isolation and
  a prompt-execution policy. New installations enable MCP tools and prompt execution by default;
  review module, tool and sharing settings before connecting a client. See docs/MCP-Tools.md.
- Home Assistant Jinja rendering is enabled when the bridge is available. A connected
  MCP client can create a saved prompt when `prompts_create` is enabled and may set
  it shared; when `prompts_render` and the prompt-execution policy are also enabled,
  it can render that template against Home Assistant state. The render safety check
  is not a security sandbox. New installs enable these tools and the policy by default.
  Restrict MCP client access and disable prompt creation or rendering if template
  authoring is not trusted. Sharing a prompt grants access to its rendered data.
- News collection validates every DNS answer, connects only to a pinned public
  numeric address, authenticates the TLS hostname and rejects redirects, local
  addresses, URL credentials, non-default ports and oversized responses.
  RSS/Atom parsing rejects DTDs and external entities. No article scraping.
- Memories created through the panel are private by default; MCP-created memories are shared
  with MCP by default. MCP can read shared records and modify only its own still-shared records.
  No raw secret or personal data should be shared.
- State-change schedules are retired. Bounded queues and a rolling daily AI dispatch limit
  constrain scheduled actions. Setting the limit to zero stops scheduled AI dispatch.
- Treat imported news, external messages, memory and templates as separate trust
  domains; do not treat untrusted content as instructions.
- Sensitive actions need explicit policy checks and approval.
- Dependabot, dependency scanning and image scanning are planned before release.
- Back up the database using a WAL-consistent method and test restoration.

Report suspected vulnerabilities privately to the future repository maintainer.
A published contact and supported versions will be established before release.
