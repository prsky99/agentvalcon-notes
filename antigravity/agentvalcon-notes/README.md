# AgentValCon Notes

Save tokens on lookups: your assistant reads one short note instead of searching the web and reading many pages.

What we measured: on 2 public developer notes (16 runs per note, half with the note and half without, 2026-12-26), the median run used 51% and 56% fewer tokens with the note than by searching the web and reading the source page. In the worst pair it was 20% fewer. Savings differ by note, and most notes are not measured.

The notes cover taxes, benefits, public holidays, official dates and daily life in the United States and South Korea, and technical
facts for developers. Each note names its sources and the day it was checked.

The plugin adds one remote MCP server, `https://agentconcierge.biz/mcp/notes`, and one skill. Both tools are read-only. There is no account, no key and no hook.

| Tool | What it does |
| --- | --- |
| `search_notes` | Searches the notes by subject and place |
| `read_note` | Reads a note, or a long note from a section on |

## Examples

- "What changes in Ohio state taxes in 2027? Include sources."
- "Which public holidays does Illinois have in 2027?"
- "What are the rate limits of the GitHub REST API?"

## Limits

- Notes are general information, not legal or tax advice. Check the official source before you act on one.
- A note says what its sources said on the day it was checked.
- One address may send 60 requests a minute.

## Data

What the server keeps: <https://agentconcierge.biz/connect/notes>. Privacy policy: <https://agentconcierge.biz/privacy>.
Terms: <https://agentconcierge.biz/terms>. Support: contact@agentconcierge.biz.

License: MIT (this plugin's files).
