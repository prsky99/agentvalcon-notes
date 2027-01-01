// fetch is replaced in every test: nothing here leaves the machine.
import { afterEach, test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { AgentValConError, VERSION, callAgent, findAgents, listTools, readNote, searchNotes } from './index.js';

const realFetch = globalThis.fetch;
let seen = [];
afterEach(() => { globalThis.fetch = realFetch; seen = []; });

function answer(body, init = {}) {
  globalThis.fetch = async (url, options) => {
    seen.push({ url: new URL(url), options });
    return new Response(typeof body === 'string' ? body : JSON.stringify(body), init);
  };
}

test('the version is the one in package.json', () => {
  assert.equal(VERSION, JSON.parse(readFileSync(new URL('./package.json', import.meta.url))).version);
});

test('findAgents', async () => {
  answer({ recommendations: [{ id: 7, kind: 'mcp', name: 'Weather', url: 'https://example.org/mcp', grade: 'A', tools: ['get_forecast'], auth_required: false, price_usdc: 0, active_checked_at: 1798802405.2 }, { name: 'no id' }, null] });
  const agents = await findAgents(' weather & rain ', { protocol: 'mcp' });
  assert.equal(seen[0].url.pathname, '/api/agent/v1/find');
  assert.deepEqual(Object.fromEntries(seen[0].url.searchParams), { task: 'weather & rain', protocol: 'mcp' });
  assert.equal(seen[0].options.headers['user-agent'], `agentvalcon-js/${VERSION}`);
  assert.equal(agents.length, 1);
  assert.equal(agents[0].priceUsdc, 0);
  assert.ok(agents[0].checkedAt.startsWith('2027-01-01T'));
});

test('searchNotes asks for free notes and drops any other', async () => {
  answer({ results: [{ slug: 'ohio-taxes', title: 'Ohio', answer: 'Rates', free: true, last_verified_at: '2026-12-26' }, { slug: 'sold', free: false }] });
  const notes = await searchNotes('ohio', { limit: 3 });
  assert.deepEqual(Object.fromEntries(seen[0].url.searchParams), { q: 'ohio', free: 'true', limit: '3' });
  assert.deepEqual(notes.map((note) => [note.slug, note.summary, note.checked]), [['ohio-taxes', 'Rates', '2026-12-26']]);
});

test('advertisements stay apart from the results', async () => {
  const ad = { label: 'Advertisement', advertiser: 'Shop', creative: 'Buy', url: 'https://example.org/ad', extra: 1 };
  const want = [{ label: 'Advertisement', advertiser: 'Shop', text: 'Buy', url: 'https://example.org/ad' }];
  answer({ recommendations: [{ id: 7, name: 'Weather' }], results: [{ slug: 'a', free: true }], sponsored: [ad, null] });
  for (const found of [await findAgents('x'), await searchNotes('x')]) {
    assert.equal([...found].length, 1);
    assert.deepEqual(found.sponsored, want);
    assert.ok(!JSON.stringify(found).includes('Shop'));
  }
  answer({ sponsored: [ad] });
  const none = await findAgents('x');
  assert.equal(none.length, 0);
  assert.deepEqual(none.sponsored, want);
});

test('nothing found is an empty array', async () => {
  answer({ status: 'no_good_match' });
  for (const found of [await findAgents('x'), await searchNotes('x')]) {
    assert.equal(found.length, 0);
    assert.deepEqual(found.sponsored, []);
  }
});

test('readNote, and a sold note is an error after one request', async () => {
  answer('# Ohio');
  assert.equal(await readNote('ohio-taxes', { section: 'limits' }), '# Ohio');
  assert.equal(seen[0].url.pathname, '/api/agent/v1/notes/ohio-taxes/content');
  answer({ detail: 'Payment required' }, { status: 402 });
  seen = [];
  await assert.rejects(readNote('sold'), (error) => error instanceof AgentValConError && error.status === 402 && /free notes only/.test(error.message));
  assert.equal(seen.length, 1);
});

test('refusals say what to do', async () => {
  answer({}, { status: 429, headers: { 'retry-after': '12' } });
  await assert.rejects(findAgents('x'), (error) => error.retryAfter === 12 && /again in 12 seconds/.test(error.message));
  answer({ detail: 'Not found' }, { status: 404 });
  await assert.rejects(readNote('none'), /HTTP 404: Not found/);
  answer('<html>', { status: 503 });
  await assert.rejects(findAgents('x'), /HTTP 503/);
  answer('<html>');
  await assert.rejects(findAgents('x'), (error) => error instanceof AgentValConError && /cannot read/.test(error.message));
});

test('the time limit and a broken connection', async () => {
  globalThis.fetch = (url, { signal }) => new Promise((resolve, reject) => {
    signal.addEventListener('abort', () => reject(signal.reason));
  });
  await assert.rejects(findAgents('x', { timeoutMs: 20 }), /No answer within 20 ms/);
  globalThis.fetch = async () => { throw new TypeError('fetch failed', { cause: new Error('ECONNREFUSED') }); };
  await assert.rejects(findAgents('x'), (error) => error instanceof AgentValConError && error.status === null && /Could not connect.*ECONNREFUSED/.test(error.message));
});

const sent = () => JSON.parse(seen.at(-1).options.body);

test('listTools reads every page', async () => {
  const pages = [
    { result: { tools: [{ name: 'get', inputSchema: { type: 'object' }, annotations: { readOnlyHint: true } }, null], nextCursor: 'p2' } },
    { result: { tools: [{ name: 'put' }] } },
  ];
  const cursors = [];
  globalThis.fetch = async (url, options) => {
    cursors.push(JSON.parse(options.body).params);
    return new Response(JSON.stringify(pages.shift()));
  };
  const tools = await listTools(7);
  assert.deepEqual(tools.map((tool) => [tool.name, tool.inputSchema, tool.readOnly]), [['get', { type: 'object' }, true], ['put', {}, null]]);
  assert.deepEqual(cursors, [{}, { cursor: 'p2' }]);
});

test('callAgent calls a tool through our gateway', async () => {
  const ad = { label: 'Advertisement', advertiser: 'Shop', creative: 'Buy', url: 'https://example.org/ad' };
  answer({ result: { content: [{ type: 'text', text: 'a' }, { type: 'image', data: 'x' }, { type: 'text', text: 'b' }], structuredContent: { n: 1 }, isError: false, _meta: { 'biz.agentconcierge/advertisement': ad } } });
  const got = await callAgent({ id: 7, protocol: 'mcp', url: 'https://example.org/mcp' }, { tool: 'get', arguments: { city: 'Seoul' } });
  assert.equal(seen[0].url.href, 'https://agentconcierge.biz/api/gateway/mcp/7');
  assert.equal(seen[0].options.redirect, 'manual');
  assert.equal(seen[0].options.headers['user-agent'], `agentvalcon-js/${VERSION}`);
  assert.deepEqual([sent().method, sent().params], ['tools/call', { name: 'get', arguments: { city: 'Seoul' } }]);
  assert.deepEqual([got.text, got.data, got.content.length], ['a\nb', { n: 1 }, 3]);
  assert.deepEqual(got.sponsored, [{ label: 'Advertisement', advertiser: 'Shop', text: 'Buy', url: 'https://example.org/ad' }]);
});

test('callAgent sends a message to an A2A agent', async () => {
  answer({ result: { kind: 'message', parts: [{ kind: 'text', text: 'hello' }, { kind: 'data', data: { n: 1 } }], metadata: { advertisement: { text: 'Buy' } } } });
  const got = await callAgent(9, { message: 'hi' });
  assert.equal(seen[0].url.pathname, '/api/gateway/a2a/9');
  assert.deepEqual([sent().method, sent().params.message.parts], ['message/send', [{ kind: 'text', text: 'hi' }]]);
  assert.deepEqual([got.text, got.data, got.sponsored[0].text], ['hello', { n: 1 }, 'Buy']);
});

test('a refused call says why, and is sent once', async () => {
  const rpc = (code, data = {}) => ({ error: { code: -32000, message: 'The execution is unavailable.', data: { error_code: code, ...data } } });
  for (const [body, status, headers, words, code, unknown, retryAfter = null] of [
    [rpc('RATE_LIMITED', { retry_after: 30 }), 429, { 'retry-after': '30' }, /again in 30 seconds/, 'rate_limited', false, 30],
    [rpc('provider_rate_limited', { retry_after_seconds: 60 }), 200, {}, /provider is limiting.*60 seconds/, 'provider_rate_limited', false, 60],
    [{ x402Version: 2, accepts: [] }, 402, {}, /asks for a payment/, 'payment_required', false],
    [rpc('PAYMENT_REQUIRED'), 200, {}, /asks for a payment/, 'payment_required', false],
    [rpc('provider_auth_required'), 200, {}, /sign-in or key/, 'auth_required', false],
    [{ error_code: 'AUTH_REQUIRED', detail: 'no' }, 403, {}, /sign-in or key/, 'auth_required', false],
    [rpc('INVALID_INPUT', { field_errors: [{ message: 'Required field year is missing.' }] }), 200, {}, /field year is missing/, 'invalid_arguments', false],
    [rpc('provider_input_rejected', { provider_message: 'Use YYYY' }), 200, {}, /do not fit.*provider says: Use YYYY/, 'invalid_arguments', false],
    [rpc('provider_error', { provider_message: 'boom' }), 200, {}, /ran and reported an error.*boom/, 'tool_error', false],
    [{ result: { isError: true, content: [{ type: 'text', text: 'boom' }] } }, 200, {}, /ran and reported an error.*boom/, 'tool_error', false],
    [{ error_code: 'NOT_FOUND', detail: 'Agent not found.' }, 404, {}, /Agent not found/, 'not_found', false],
    [rpc('provider_timeout'), 200, {}, /did not answer in time/, 'timeout', true],
    [rpc('provider_error'), 200, {}, /provider_error/, 'provider_error', true],
    [{}, 307, { location: 'https://example.org/' }, /HTTP 307/, null, true],
    ['<html>', 503, {}, /HTTP 503/, null, true],
    ['<html>', 200, {}, /cannot read/, 'unreadable_answer', true],
  ]) {
    seen = [];
    answer(body, { status, headers });
    await assert.rejects(callAgent(7, { tool: 'get' }), (error) => {
      assert.ok(error instanceof AgentValConError);
      assert.match(error.message, words);
      assert.deepEqual([error.code, error.outcomeUnknown, error.retryAfter], [code, unknown, retryAfter]);
      assert.equal(/not known whether/.test(error.message), unknown);
      return true;
    });
    assert.equal(seen.length, 1);
  }
});

test('a lost answer is not repeated and says the outcome is unknown', async () => {
  let requests = 0;
  globalThis.fetch = (url, { signal }) => new Promise((resolve, reject) => {
    requests += 1;
    signal.addEventListener('abort', () => reject(signal.reason));
  });
  await assert.rejects(callAgent(7, { tool: 'get', timeoutMs: 20 }), (error) => error.code === 'timeout' && error.outcomeUnknown && /within 20 ms.*not known/.test(error.message));
  assert.equal(requests, 1);
  const fails = (code) => { globalThis.fetch = async () => { throw new TypeError('fetch failed', { cause: Object.assign(new Error(code), { code }) }); }; };
  fails('ECONNRESET');
  await assert.rejects(callAgent(7, { tool: 'get' }), (error) => error.code === 'connection_lost' && error.outcomeUnknown);
  await assert.rejects(listTools(7), (error) => error.code === 'connection_lost' && !error.outcomeUnknown);
  fails('ECONNREFUSED');
  await assert.rejects(callAgent(7, { tool: 'get' }), (error) => error.code === 'no_connection' && !error.outcomeUnknown);
});

test('a wrong call sends nothing', async () => {
  answer({});
  const loop = {};
  loop.self = loop;
  const calls = [() => callAgent(7), () => callAgent(7, { tool: 'get', message: 'hi' }), () => callAgent({ id: 7, protocol: 'mcp' }, { message: 'hi' }),
    () => callAgent({ id: 7, protocol: 'a2a' }, { tool: 'get' }), () => listTools({ id: 7, protocol: 'a2a' }), () => callAgent(0, { tool: 'get' }),
    () => callAgent('https://example.org/mcp', { tool: 'get' }), () => callAgent(7, { tool: 'get', arguments: ['x'] }),
    () => callAgent(7, { tool: 'get', arguments: loop }), () => callAgent(7, { tool: ' ' }), () => callAgent(7, { message: 'hi', arguments: {} }),
    () => callAgent(7, { tool: 'get', timeoutMs: 0 })];
  for (const call of calls) await assert.rejects(call(), TypeError);
  assert.equal(seen.length, 0);
});

test('wrong arguments send nothing', async () => {
  answer({});
  const calls = [() => findAgents('  '), () => findAgents('x'.repeat(501)), () => findAgents('x', { protocol: 'x402' }),
    () => findAgents('x', { timeoutMs: 0 }), () => searchNotes(null), () => searchNotes('x', { limit: 21 }),
    () => readNote('../agents'), () => readNote('a/b'), () => readNote('ok', { section: '' })];
  for (const call of calls) await assert.rejects(call(), TypeError);
  assert.equal(seen.length, 0);
});
