// Read-only client for the public AgentValCon API. It only sends GET requests and never pays, signs in or calls an agent.
export const VERSION = '0.1.0';
const BASE_URL = 'https://agentconcierge.biz';
export const DIRECTORY_MCP_URL = `${BASE_URL}/mcp/directory`;
export const NOTES_MCP_URL = `${BASE_URL}/mcp/notes`;

// A request that gave no answer. status: the HTTP status (null when no answer came); retryAfter: seconds to wait, when named.
export class AgentValConError extends Error {
  constructor(message, { status = null, retryAfter = null, cause } = {}) {
    super(message, cause === undefined ? undefined : { cause });
    this.name = 'AgentValConError';
    this.status = status;
    this.retryAfter = retryAfter;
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

async function get(path, params, timeoutMs, read) {
  if (typeof timeoutMs !== 'number' || !(timeoutMs > 0) || !Number.isFinite(timeoutMs)) {
    throw new TypeError('timeoutMs must be a number of milliseconds above 0');
  }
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

// A plain array of what fits. Its `sponsored` property holds the advertisements that came with the answer: they are never in
// the array and do not affect its order.
function results(items, body) {
  const sponsored = rows(body?.sponsored).map((row) => ({
    label: row.label || 'Advertisement',
    advertiser: row.advertiser || '',
    text: row.creative || '',
    url: row.url || '',
  }));
  return Object.defineProperty(items, 'sponsored', { value: sponsored });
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
