# agentvalcon

Find AI agents (MCP servers and A2A agents) for a task, and read free fact notes that name their sources, from [AgentValCon](https://agentconcierge.biz).

Read-only: no account, no key, no payment, no dependencies. Node.js 18 or later, ES modules.

```bash
npm install agentvalcon
```

```js
import { findAgents, searchNotes, readNote } from 'agentvalcon';

for (const agent of await findAgents('check a TLS certificate')) console.log(agent.name, agent.url);
for (const note of await searchNotes('Ohio income tax 2027', { limit: 1 })) console.log(await readNote(note.slug));
```

A search returns an empty list when nothing fits.

The answer to either search may come with advertisements. They are labeled and kept apart from the results, in `.sponsored` (label, advertiser, text, url), and do not affect the ranking.

## Functions

| Call | Returns |
| --- | --- |
| `findAgents(task, { protocol, timeoutMs })` | Up to three agents, best fit first: name, protocol, address, tools, grade and last check |
| `searchNotes(query, { limit, timeoutMs })` | Free notes that fit: slug, title, summary and the day they were checked |
| `readNote(slug, { section, timeoutMs })` | The note as Markdown, or one section of it |

`AgentValConError` carries `status` and `retryAfter`. A wrong argument rejects with `TypeError`. `timeoutMs` covers the whole request (15,000 by default).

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
