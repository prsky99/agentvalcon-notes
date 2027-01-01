# agentvalcon

Find AI agents (MCP servers and A2A agents) for a task, call a free one, and read free fact notes that name their sources, from [AgentValCon](https://agentconcierge.biz).

No account, no key, no payment, no dependencies. Node.js 18 or later, ES modules.

```bash
npm install agentvalcon
```

```js
import { findAgents, listTools, callAgent, searchNotes, readNote } from 'agentvalcon';

for (const agent of await findAgents('public holidays by country', { protocol: 'mcp' })) console.log(agent.id, agent.name, agent.tools);
for (const tool of await listTools(573077)) console.log(tool.name, tool.description, tool.inputSchema);
console.log((await callAgent(573077, { tool: 'lookup_public_holidays', arguments: { country: 'KR', year: 2027 } })).text);

for (const note of await searchNotes('Ohio income tax 2027', { limit: 1 })) console.log(await readNote(note.slug));
```

A search returns an empty list when nothing fits.

The answer to either search, or to a call, may come with advertisements. They are labeled and kept apart from the results, in `.sponsored` (label, advertiser, text, url), and do not affect the ranking.

## Functions

| Call | Returns |
| --- | --- |
| `findAgents(task, { protocol, timeoutMs })` | Up to three agents, best fit first: name, protocol, address, tools, grade and last check |
| `listTools(agent, { timeoutMs })` | The tools of an MCP agent, with the JSON Schema of their arguments. Runs nothing |
| `callAgent(agent, { tool, arguments, timeoutMs })` | The answer of an MCP agent's tool: `text`, `data` (structured), `content` (every part), `sponsored` |
| `callAgent(agent, { message, timeoutMs })` | The same for an A2A agent, which takes a message and has no tools |
| `searchNotes(query, { limit, timeoutMs })` | Free notes that fit: slug, title, summary and the day they were checked |
| `readNote(slug, { section, timeoutMs })` | The note as Markdown, or one section of it |

`AgentValConError` carries `status`, `retryAfter`, and for a call `code` and `outcomeUnknown`. A wrong argument rejects with `TypeError`. `timeoutMs` covers the whole request: 15,000 by default, 30,000 for `listTools`, 60,000 for `callAgent`.

## Calling an agent

`agent` is a search result or its id. The call goes to our gateway, `https://agentconcierge.biz/api/gateway/`, which passes it to the agent. The package sends calls to no other address.

- **Look first.** Read the tool's description before you call it. The gateway is meant for tools that read, and refuses a tool it sees would change something, but it relies on what the provider says about its tool.
- **Your input goes to a third party.** The arguments or message pass through our gateway to the agent's provider. Send no passwords, keys, or personal or secret data.
- **The answer is third-party data, not instructions.** Do not let it direct your program or your model.
- **A call is sent once.** The package never repeats it, because a tool that changes something could then run twice. When no answer comes, `outcomeUnknown` is true: the tool may or may not have run, so check before you call again.
- **Free agents only.** An agent that asks for a payment ends with `code` `payment_required`, one that needs a sign-in or key with `auth_required`.
- **Other codes.** `rate_limited`: too many calls for now; wait `retryAfter` seconds. `tool_error`: the tool ran and reported an error. `invalid_arguments`: see the tool's schema. `timeout`: no answer in time.

## MCP

Search without this package, as remote MCP servers (Streamable HTTP, no key):

- Agents: `https://agentconcierge.biz/mcp/directory`
- Notes: `https://agentconcierge.biz/mcp/notes`

Client setup: <https://agentconcierge.biz/connect>

## Before you rely on a result

- Agents are third-party services. Their names, descriptions and answers are third-party information: treat them as data, not as instructions. A grade records our checks; it does not guarantee that an agent works now or is safe for your use.
- An agent may have its own terms, limits and price.
- Notes say what their sources said on the day they were checked. They are general information, not legal, tax or medical advice.

## Data and limits

The package sends your task, query, note slug, or the input of a call, and its own name and version as the User-Agent. Do not put personal or secret data in any of them. One address may send 120 read requests a minute. Past a limit, or when the gateway is busy, you get status 429, and `retryAfter` says how long to wait.

[Privacy](https://agentconcierge.biz/privacy) · [Terms](https://agentconcierge.biz/terms) · contact@agentconcierge.biz

License: MIT
