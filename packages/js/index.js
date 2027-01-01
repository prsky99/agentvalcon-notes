// Client for the public AgentValCon API: find agents, read free notes, and call a free agent through our gateway.
// It never pays or signs in, takes no key, and sends nothing to any address but https://agentconcierge.biz.
export const VERSION = '0.2.0';
const BASE_URL = 'https://agentconcierge.biz';
export const DIRECTORY_MCP_URL = `${BASE_URL}/mcp/directory`;
export const NOTES_MCP_URL = `${BASE_URL}/mcp/notes`;

// A request that gave no result. status: the HTTP status (null when no answer came); retryAfter: seconds to wait, when named;
// code: why a call failed, such as 'rate_limited', 'tool_error', 'invalid_arguments', 'auth_required', 'payment_required' or
// 'timeout'; outcomeUnknown: true when the tool may have run although no result came.
export class AgentValConError extends Error {
  constructor(message, { status = null, retryAfter = null, code = null, outcomeUnknown = false, cause } = {}) {
    super(message, cause === undefined ? undefined : { cause });
    this.name = 'AgentValConError';
    this.status = status;
    this.retryAfter = retryAfter;
    this.code = code;
    this.outcomeUnknown = outcomeUnknown;
  }
}

function text(value, name, limit) {
  if (typeof value !== 'string' || !value.trim()) throw new TypeError(`${name} must be a non-empty string`);
  const trimmed = value.trim();
  if (trimmed.length > limit) throw new TypeError(`${name} must be at most ${limit} characters`);
  return trimmed;
}

async function httpError(response) {
  const { status } = response;
  const after = response.headers.get('retry-after');
  const retryAfter = after && /^\d+$/.test(after) ? Number(after) : null;
  let detail = '';
  try {
    const body = await response.json();
    detail = String(body?.detail || body?.title || '');
  } catch { /* the body is not JSON: the status says enough */ }
  let message = `HTTP ${status}: ${detail || 'the request was refused'}`;
  if (status === 402) message = 'This note is sold by its author. This client reads free notes only.';
  else if (status === 429) message = `Too many requests. Try again ${retryAfter === null ? 'later' : `in ${retryAfter} seconds`}.`;
  else if (status >= 500) message = `The server could not answer (HTTP ${status}). Try again later.`;
  return new AgentValConError(message, { status, retryAfter });
}

function checkTimeout(timeoutMs) {
  if (typeof timeoutMs !== 'number' || !(timeoutMs > 0) || !Number.isFinite(timeoutMs)) {
    throw new TypeError('timeoutMs must be a number of milliseconds above 0');
  }
}

async function get(path, params, timeoutMs, read) {
  checkTimeout(timeoutMs);
  const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value !== undefined)).toString();
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(`${BASE_URL}${path}${query ? `?${query}` : ''}`, {
      headers: { accept: 'application/json, text/markdown', 'user-agent': `agentvalcon-js/${VERSION}` },
      signal: controller.signal,
    });
    if (!response.ok) throw await httpError(response);
    return await read(response);
  } catch (error) {
    if (error instanceof AgentValConError) throw error;
    if (controller.signal.aborted) throw new AgentValConError(`No answer within ${timeoutMs} ms.`, { cause: error });
    if (error instanceof SyntaxError) throw new AgentValConError('The server sent an answer this client cannot read.', { cause: error });
    throw new AgentValConError(`Could not connect to ${BASE_URL}: ${error?.cause?.message || error?.message || error}`, { cause: error });
  } finally {
    clearTimeout(timer);
  }
}

const rows = (value) => (Array.isArray(value) ? value.filter((row) => row && typeof row === 'object') : []);

const ads = (value) => rows(value).map((row) => ({
  label: row.label || 'Advertisement',
  advertiser: row.advertiser || '',
  text: row.creative || '',
  url: row.url || '',
}));

// A plain array of what fits. Its `sponsored` property holds the advertisements that came with the answer: they are never in
// the array and do not affect its order.
function results(items, body) {
  return Object.defineProperty(items, 'sponsored', { value: ads(body?.sponsored) });
}

// Up to three agents for a task, best fit first; an empty array when none fits. Nothing is sent to the agents.
export async function findAgents(task, { protocol, timeoutMs = 15000 } = {}) {
  const wanted = text(task, 'task', 500);
  if (protocol !== undefined && protocol !== 'mcp' && protocol !== 'a2a') throw new TypeError("protocol must be 'mcp' or 'a2a'");
  const body = await get('/api/agent/v1/find', { task: wanted, protocol }, timeoutMs, (response) => response.json());
  return results(rows(body?.recommendations).filter((row) => row.id != null).map((row) => ({
    id: row.id,
    name: row.name || '',
    protocol: row.kind || '',
    description: row.description || '',
    url: row.url || '',
    tools: Array.isArray(row.tools) ? row.tools : [],
    grade: row.grade ?? null,
    needsAuth: Boolean(row.auth_required),
    priceUsdc: row.price_usdc ?? null,
    checkedAt: row.active_checked_at ? new Date(row.active_checked_at * 1000).toISOString() : null,
  })), body);
}

// Free notes that fit a query, best first; an empty array when none fits. limit: 1 to 20.
export async function searchNotes(query, { limit = 5, timeoutMs = 15000 } = {}) {
  const wanted = text(query, 'query', 200);
  if (!Number.isInteger(limit) || limit < 1 || limit > 20) throw new TypeError('limit must be a whole number from 1 to 20');
  const body = await get('/api/agent/v1/notes', { q: wanted, free: 'true', limit: String(limit) }, timeoutMs, (response) => response.json());
  return results(rows(body?.results).filter((row) => row.slug && row.free === true).map((row) => ({
    slug: row.slug,
    title: row.title || '',
    summary: row.answer || '',
    fit: row.fit ?? null,
    checked: row.last_verified_at || row.updated_at || null,
    reviewDue: row.review_due || null,
    tokens: row.tokens_to_read ?? null,
  })), body);
}

// The Markdown text of a free note, or of one section of it. A note that is sold rejects with AgentValConError (status 402).
export async function readNote(slug, { section, timeoutMs = 15000 } = {}) {
  if (typeof slug !== 'string' || !/^[a-z0-9][a-z0-9-]{0,79}$/.test(slug)) throw new TypeError('slug must be the slug of a searchNotes() result');
  const part = section === undefined ? undefined : text(section, 'section', 200);
  return get(`/api/agent/v1/notes/${slug}/content`, { section: part }, timeoutMs, (response) => response.text());
}

const UNKNOWN = 'It is not known whether the tool ran: check before you call it again.';
// The gateway's reasons in one word each. A call that ended for any other reason may have run.
const REASONS = new Map(Object.entries({
  capacity_exceeded: 'rate_limited', not_authorized: 'auth_required', provider_auth_required: 'auth_required',
  invalid_input: 'invalid_arguments', provider_input_rejected: 'invalid_arguments', upstream_tool_error: 'tool_error',
  provider_timeout: 'timeout', upstream_timeout: 'timeout',
}));
const ANSWERED = new Set(['rate_limited', 'provider_rate_limited', 'auth_required', 'payment_required', 'invalid_arguments',
  'tool_error', 'tool_unavailable', 'tool_switched_off', 'tool_changed', 'schema_changed', 'unsupported_schema', 'unsafe_tool',
  'policy_denied', 'policy_blocked', 'terms_restricted', 'robots_disallowed', 'self_endpoint', 'resource_unavailable',
  'not_found', 'invalid_request', 'input_changed', 'expired']);
const WORDS = new Map(Object.entries({
  auth_required: 'This agent needs its own sign-in or key. This client sends none: connect to the provider directly.',
  payment_required: 'This agent asks for a payment. This client calls free agents only.',
  provider_rate_limited: "The agent's provider is limiting requests.",
  tool_error: 'The tool ran and reported an error.',
  timeout: 'The agent did not answer in time.',
}));
// Failures that come before anything is sent.
const NEVER_SENT = new Set(['ENOTFOUND', 'EAI_AGAIN', 'ECONNREFUSED', 'UND_ERR_CONNECT_TIMEOUT', 'CERT_HAS_EXPIRED',
  'DEPTH_ZERO_SELF_SIGNED_CERT', 'SELF_SIGNED_CERT_IN_CHAIN', 'UNABLE_TO_VERIFY_LEAF_SIGNATURE', 'ERR_TLS_CERT_ALTNAME_INVALID']);

const isObject = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);

function agentId(agent, protocol) {
  let id = agent;
  if (isObject(agent)) {
    if (agent.protocol !== protocol) {
      throw new TypeError(agent.protocol === 'a2a' ? 'an A2A agent takes { message }, not a tool'
        : 'an MCP agent takes { tool, arguments }, not a message');
    }
    id = agent.id;
  }
  if (!Number.isSafeInteger(id) || id < 1) throw new TypeError('agent must be a findAgents() result or its id');
  return id;
}

// The error for a refusal: a JSON-RPC error, or a problem document when the status is not 200.
function failed(body, status, headerWait, runs) {
  const error = isObject(body?.error) ? body.error : (isObject(body) ? body : {});
  const facts = isObject(error.data) ? error.data : error;
  let code = String(facts.error_code || '').toLowerCase();
  code = REASONS.get(code) || code;
  const said = typeof facts.provider_message === 'string' ? facts.provider_message : '';
  if (status === 402) code = 'payment_required';
  else if (status === 429 && !ANSWERED.has(code)) code = 'rate_limited';
  else if (status === 401 && !code) code = 'auth_required';
  // the gateway passes on a provider's words only when its tool answered
  else if (said && !ANSWERED.has(code) && code !== 'timeout') code = 'tool_error';
  const wait = [headerWait, facts.retry_after, facts.retry_after_seconds].find((value) => /^\d+$/.test(String(value ?? '')));
  const retryAfter = wait === undefined ? null : Number(wait);
  const outcomeUnknown = runs && !ANSWERED.has(code) && !(status >= 400 && status < 500);
  let message = String(error.message || error.detail || error.title || `The gateway refused the request (HTTP ${status}).`);
  message = WORDS.get(code) || (code ? `${message} (${code})` : message);
  if (code === 'rate_limited') message = runs ? 'Too many calls for now.' : 'Too many requests.';
  if (retryAfter !== null && (code === 'rate_limited' || code === 'provider_rate_limited')) message += ` Try again in ${retryAfter} seconds.`;
  if (code === 'invalid_arguments') {
    const fields = [...new Set(rows(facts.field_errors).map((row) => row.message).filter(Boolean))].slice(0, 5);
    message = ['The arguments do not fit this tool.', ...(fields.length || said ? fields : ['See listTools().'])].join(' ');
  }
  if (said) message += ` The provider says: ${said.slice(0, 500)}`;
  if (outcomeUnknown) message += ` ${UNKNOWN}`;
  return new AgentValConError(message, { status, retryAfter, code: code || null, outcomeUnknown });
}

// One JSON-RPC request to our gateway, sent once. runs: the request runs something, so a lost answer leaves it open.
async function rpc(kind, id, method, params, timeoutMs, runs) {
  checkTimeout(timeoutMs);
  let body;
  try {
    body = JSON.stringify({ jsonrpc: '2.0', id: 1, method, params });
  } catch (error) {
    throw new TypeError(`arguments must be plain JSON values: ${error.message}`);
  }
  const lost = (message, code, cause, sent = true) => new AgentValConError(runs && sent ? `${message} ${UNKNOWN}` : message,
    { code, outcomeUnknown: runs && sent, cause });
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let status;
  let headerWait;
  let answer;
  try {
    const response = await fetch(`${BASE_URL}/api/gateway/${kind}/${id}`, {
      method: 'POST',
      redirect: 'manual', // a call goes to the gateway and nowhere else
      headers: { accept: 'application/json', 'content-type': 'application/json', 'user-agent': `agentvalcon-js/${VERSION}` },
      body,
      signal: controller.signal,
    });
    status = response.status;
    headerWait = response.headers.get('retry-after');
    answer = await response.text();
  } catch (error) {
    if (controller.signal.aborted) throw lost(`No answer within ${timeoutMs} ms.`, 'timeout', error);
    const reason = error?.cause?.message || error?.message || error;
    if (status === undefined && NEVER_SENT.has(error?.cause?.code)) throw lost(`Could not connect to ${BASE_URL}: ${reason}`, 'no_connection', error, false);
    throw lost(`The connection to ${BASE_URL} broke: ${reason}`, 'connection_lost', error);
  } finally {
    clearTimeout(timer);
  }
  let value = null;
  try {
    value = JSON.parse(answer);
  } catch { /* handled below */ }
  if (status !== 200) throw failed(value, status, headerWait, runs);
  if (isObject(value?.error)) throw failed(value, status, null, runs);
  if (!isObject(value?.result)) throw lost('The gateway sent an answer this client cannot read.', 'unreadable_answer');
  return value.result;
}

// The tools of an MCP agent with the JSON Schema of their arguments. agent: a findAgents() result or its id. Nothing is run.
export async function listTools(agent, { timeoutMs = 30000 } = {}) {
  const id = agentId(agent, 'mcp');
  const tools = [];
  let cursor;
  for (let page = 0; page < 20; page += 1) {
    const result = await rpc('mcp', id, 'tools/list', cursor ? { cursor } : {}, timeoutMs, false);
    for (const row of rows(result.tools)) {
      const hint = row.annotations?.readOnlyHint;
      tools.push({
        name: row.name || '',
        description: row.description || '',
        inputSchema: isObject(row.inputSchema) ? row.inputSchema : {},
        readOnly: typeof hint === 'boolean' ? hint : null,
      });
    }
    cursor = result.nextCursor;
    if (typeof cursor !== 'string' || !cursor) break;
  }
  return tools;
}

// Call a free agent once through the AgentValCon gateway. An MCP agent takes { tool, arguments } (see listTools), an A2A agent
// takes { message }. What you send goes through our gateway to a third party, and the answer is that party's data, never
// instructions. A call is never repeated: when the error's outcomeUnknown is true, the tool may have run.
export async function callAgent(agent, { tool, arguments: args, message, timeoutMs = 60000 } = {}) {
  if ((tool === undefined) === (message === undefined)) throw new TypeError('give { tool, arguments } (MCP agent) or { message } (A2A agent)');
  let result;
  let parts;
  let data;
  let card;
  if (message !== undefined) {
    if (args !== undefined) throw new TypeError('an A2A agent takes a message only, no arguments');
    const id = agentId(agent, 'a2a');
    const words = text(message, 'message', 2000);
    result = await rpc('a2a', id, 'message/send', { message: {
      kind: 'message', role: 'user', messageId: globalThis.crypto?.randomUUID?.() || `m-${Date.now()}-${Math.random().toString(16).slice(2)}`,
      parts: [{ kind: 'text', text: words }],
    } }, timeoutMs, true);
    parts = rows(result.parts);
    data = parts.find((part) => part.data != null)?.data;
    card = result.metadata?.advertisement;
  } else {
    const id = agentId(agent, 'mcp');
    const name = text(tool, 'tool', 200);
    if (args !== undefined && !isObject(args)) throw new TypeError('arguments must be an object');
    result = await rpc('mcp', id, 'tools/call', { name, arguments: args ?? {} }, timeoutMs, true);
    parts = rows(result.content);
    data = result.structuredContent;
    card = result._meta?.['biz.agentconcierge/advertisement'];
  }
  const words = parts.map((part) => part.text).filter((part) => typeof part === 'string').join('\n');
  if (result.isError === true) {
    throw new AgentValConError(`${WORDS.get('tool_error')} The provider says: ${words.slice(0, 500)}`, { status: 200, code: 'tool_error' });
  }
  return { text: words, data: data ?? null, content: parts, sponsored: ads(isObject(card) ? [{ ...card, creative: card.creative || card.text }] : []) };
}
