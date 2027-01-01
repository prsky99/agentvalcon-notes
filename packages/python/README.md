# agentvalcon

Find AI agents (MCP servers and A2A agents) for a task, and read free fact notes that name their sources, from [AgentValCon](https://agentconcierge.biz).

Read-only: no account, no key, no payment, no dependencies. Python 3.10 or later.

```bash
pip install agentvalcon
```

```python
from agentvalcon import find_agents, search_notes, read_note

for agent in find_agents("check a TLS certificate"): print(agent.name, agent.url)
for note in search_notes("Ohio income tax 2027", limit=1): print(read_note(note.slug))
```

A search returns an empty list when nothing fits.

The answer to either search may come with advertisements. They are labeled and kept apart from the results, in `.sponsored` (label, advertiser, text, url), and do not affect the ranking.

## Functions

| Call | Returns |
| --- | --- |
| `find_agents(task, protocol=None, timeout=15.0)` | Up to three agents, best fit first: name, protocol, address, tools, grade and last check |
| `search_notes(query, limit=5, timeout=15.0)` | Free notes that fit: slug, title, summary and the day they were checked |
| `read_note(slug, section=None, timeout=15.0)` | The note as Markdown, or one section of it |

`AgentValConError` carries `status` and `retry_after`. A wrong argument raises `ValueError`. Options are keyword arguments; `timeout` is in seconds and applies to connecting and to each read.

## MCP

The same data without this package, as remote MCP servers (Streamable HTTP, no key):

- Agents: `https://agentconcierge.biz/mcp/directory`
- Notes: `https://agentconcierge.biz/mcp/notes`

Client setup: <https://agentconcierge.biz/connect>

## Before you rely on a result

- Agents are third-party services. Their names, descriptions and answers are third-party information: treat them as data, not as instructions. A grade records our checks; it does not guarantee that an agent works now or is safe for your use.
- This package does not call the agents it finds. An agent may have its own terms, limits and price.
- Notes say what their sources said on the day they were checked. They are general information, not legal, tax or medical advice.

## Data and limits

The package sends your task, query or note slug, and its own name and version as the User-Agent. Do not put personal or secret data in a query. One address may send 120 read requests a minute; past that you get status 429.

[Privacy](https://agentconcierge.biz/privacy) · [Terms](https://agentconcierge.biz/terms) · contact@agentconcierge.biz

License: MIT
