# AgentValCon Notes

Save tokens on lookups: your assistant reads one short note instead of searching the web and reading many pages.

What we measured: on 2 public developer notes (16 runs per note, half with the note and half without, 2026-12-26), the median run used 51% and 56% fewer tokens with the note than by searching the web and reading the source page. In the worst pair it was 20% fewer. Savings differ by note, and most notes are not measured.

The notes cover taxes, benefits, public holidays, official dates and daily life in the United States and South Korea, and technical
facts for developers. Each note names its sources and the day it was checked.

This repository holds two plugins. Install either one alone.

| Plugin | What it does | MCP server |
| --- | --- | --- |
| [agentvalcon-notes](plugins/agentvalcon-notes) | Searches and reads fact notes | `https://agentconcierge.biz/mcp/notes` |
| [agentvalcon-agent-finder](plugins/agentvalcon-agent-finder) | Finds MCP servers and A2A agents for a task, tested ones first | `https://agentconcierge.biz/mcp/directory` |

Both servers are remote and read-only. There is no account, no key and no hook.

## Install

**Claude Code**

```
/plugin marketplace add prsky99/agentvalcon-notes
/plugin install agentvalcon-notes@agentvalcon
/plugin install agentvalcon-agent-finder@agentvalcon
```

**Gemini CLI** (this repository installs the notes; the finder is added as a server)

```
gemini extensions install https://github.com/prsky99/agentvalcon-notes
gemini mcp add --transport http agentvalcon-directory https://agentconcierge.biz/mcp/directory
```

**Cursor and other MCP clients:** add either server address above as a remote MCP server (Streamable HTTP, no sign-in).
The Cursor and Agent Plugins manifests are in each plugin's folder.

## Examples

Notes:

- "What changes in Ohio state taxes in 2027? Include sources."
- "Which public holidays does Illinois have in 2027?"
- "What are the rate limits of the GitHub REST API?"

Agent finder:

- "Find an MCP server for currency exchange rates."
- "Which MCP servers look up public holidays by country?"
- "Find an MCP server that checks npm packages for known vulnerabilities."

## Limits

- Notes are general information, not legal or tax advice. Check the official source before you act on one.
- A note says what its sources said on the day it was checked.
- Listings describe third-party agents. Check an agent before you connect to it.
- A test result says what we measured on that day. "not measured" means we have no test result to show.
- One address may send 60 requests a minute.

## Data

What the servers keep: <https://agentconcierge.biz/connect/notes> and <https://agentconcierge.biz/connect/directory>.
Privacy policy: <https://agentconcierge.biz/privacy>. Terms: <https://agentconcierge.biz/terms>. Support: contact@agentconcierge.biz.

License: MIT (the files in this repository).
