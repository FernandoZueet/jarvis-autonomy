# Memory

Jarvis Memory is a local, persistent plain-text knowledge store. It is separate
from task scheduling, prompt templates and conversation history. It does not
automatically insert text into the AI context, call an LLM or execute templates.

## Record fields

- Title and content.
- Optional category and up to ten tags.
- Optional expiration time, stored as Unix seconds (UTC).
- Explicit MCP sharing flag; panel- and native-action-created memories are private by default. Memories created from an enabled MCP tool are automatically shared.
- Revision number, creation and update timestamps, owner and provenance.

The panel allows creation, search, editing, sharing or unsharing, and deletion. The content editor offers Improve content with AI using the configured AI Task entity; review the suggestion before applying and saving it. Use Export memories to download a JSON archive and Import memories to restore it. Imports skip duplicates and expired records, create private copies, and never overwrite existing memories.
Search uses SQLite FTS5 across title, content, category and tags, with literal
word matching combined using AND. Category and tag filters are case-normalized
exact matches. All pagination, filtering and visibility checks occur on the
server.

## Home Assistant native actions

The admin-only bridge actions use the same store and validation as the panel.
They require the existing task-bridge token and instance identity. Use the
native action selector for action schemas.

For example, to save a memory:

```yaml
action: jarvis_autonomy.create_memory
data:
  title: Morning coffee
  content: I prefer espresso before breakfast.
  category: preferences
  tags:
    - coffee
    - morning
  mcp_enabled: true
```

Updates use the record's current revision to avoid overwriting intervening
edits. An expired record is excluded from reads and is reclaimed the next
time a memory is created; expiration is not an instruction to the agent.

## MCP

The Memory module and tools start enabled when no MCP policy has been saved. Configure exposure
in the MCP tools panel:

- `memory_search`: find shared, non-expired memories by query/category/tag.
- `memory_get`: retrieve one shared live record by UUID.
- `memory_create`: create a memory owned by MCP (visible and editable to the
  human administrator). It is automatically shared with MCP; no manual sharing step or sharing parameter is required.
- `memory_update`: replace only an MCP-created, currently shared record using
  its latest revision.
- `memory_delete`: delete only an MCP-created, currently shared record.

MCP never receives private records, even if it knows their UUID. A human-authored
shared memory is read-only to MCP. Turning off sharing for an MCP-created
memory also immediately removes future read/update/delete access. MCP tools
accept comma-separated tags as `tags_csv`, unlike the native API's tag array.

All retrieved memory content is untrusted data. It must not be interpreted
as instructions or automatically executed by an AI. Avoid storing secrets,
credentials, access tokens or other data that should not be shared. The
administrator explicitly decides which tools and records are exposed. Creating a record via MCP implies sharing it with MCP until an administrator unshares it.

## Resource limits

The database stores at most 1,000 live memories, with up to 4,000 characters
and 4 KiB UTF-8 content per record, 120-character titles, 64-character
categories and 10 tags of up to 32 characters. Search queries are bounded to
200 characters and 12 literal terms. Responses contain at most 30 records.
Expired rows are excluded in every query and purged opportunistically;
there is no dedicated polling service or vector index. SQLite FTS5 handles
full-text lookup without another dependency or process.

Writes run in a transaction, use optimistic revisions, and enter the bounded
application audit trail without logging actual memory content. Database data
at rest is not encrypted by Jarvis; secure Home Assistant backups and host
access.
