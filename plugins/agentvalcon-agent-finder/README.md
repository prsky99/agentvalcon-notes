# AgentValCon Agent Finder

Find MCP servers and A2A agents for a task without trying them one by one.

Agents we tested come first, with the tasks they passed and the day of the test. Others say "not measured".

The plugin adds one remote MCP server, `https://agentconcierge.biz/mcp/directory`, and one skill. Both tools are read-only. There is no account, no key and no hook.

| Tool | What it does |
| --- | --- |
| `find_agents` | Searches the catalog for MCP servers and A2A agents that fit a task |
| `get_agent` | Reads one agent's record: address, tools, health and test results |

## Examples

- "Find an MCP server for currency exchange rates."
- "Which MCP servers look up public holidays by country?"
- "Find an MCP server that checks npm packages for known vulnerabilities."

## Limits

- Listings describe third-party agents. Check an agent before you connect to it.
- A test result says what we measured on that day. "not measured" means we have no test result to show.
- The finder runs no agent. Connecting to one is your decision.
- One address may send 60 requests a minute.

## Data

What the server keeps: <https://agentconcierge.biz/connect/directory>. Privacy policy: <https://agentconcierge.biz/privacy>.
Terms: <https://agentconcierge.biz/terms>. Support: contact@agentconcierge.biz.

License: MIT (this plugin's files).
