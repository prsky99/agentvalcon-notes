// fetch is replaced in every test: nothing here leaves the machine.
import { afterEach, test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { AgentValConError, VERSION, findAgents, readNote, searchNotes } from './index.js';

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

test('wrong arguments send nothing', async () => {
  answer({});
  const calls = [() => findAgents('  '), () => findAgents('x'.repeat(501)), () => findAgents('x', { protocol: 'x402' }),
    () => findAgents('x', { timeoutMs: 0 }), () => searchNotes(null), () => searchNotes('x', { limit: 21 }),
    () => readNote('../agents'), () => readNote('a/b'), () => readNote('ok', { section: '' })];
  for (const call of calls) await assert.rejects(call(), TypeError);
  assert.equal(seen.length, 0);
});
