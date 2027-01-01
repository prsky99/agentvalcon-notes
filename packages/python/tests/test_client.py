"""The client against a small local server: no test here leaves the machine."""
import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler
from socketserver import TCPServer      # HTTPServer looks up the machine's name when it starts, which can take seconds
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import agentvalcon
from agentvalcon import client

AGENT = {'id': 7, 'kind': 'mcp', 'name': 'Weather', 'description': 'Forecasts', 'url': 'https://example.org/mcp', 'grade': 'A',
         'tools': ['get_forecast'], 'auth_required': False, 'price_usdc': 0.0, 'active_checked_at': 1798802405.2}
NOTE = {'slug': 'ohio-taxes', 'title': 'Ohio taxes', 'answer': 'Rates', 'fit': 0.9, 'free': True, 'last_verified_at': '2026-12-26',
        'review_due': '2027-06-01', 'tokens_to_read': 900}


class Handler(BaseHTTPRequestHandler):
    answers: list = []
    seen: list = []
    sent: list = []

    def do_GET(self):
        self.seen.append((self.path, dict(self.headers)))
        status, headers, body, wait = self.answers.pop(0)
        time.sleep(wait)
        try:
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode())
        except OSError:      # the client stopped waiting
            pass

    def do_POST(self):
        self.sent.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
        self.do_GET()

    def log_message(self, *args):
        pass


class ClientTest(unittest.TestCase):
    def setUp(self):
        Handler.answers, Handler.seen, Handler.sent = [], [], []
        self.server = TCPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True).start()
        patch = mock.patch.object(client, 'BASE_URL', f'http://127.0.0.1:{self.server.server_address[1]}')
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def answer(self, body, status=200, headers=None, wait=0.0):
        Handler.answers.append((status, headers or {}, body, wait))

    def asked(self):
        path, headers = Handler.seen[-1]
        parts = urlsplit(path)
        return parts.path, {k: v[0] for k, v in parse_qs(parts.query).items()}, headers

    def test_find_agents(self):
        self.answer({'recommendations': [AGENT, {'name': 'no id'}, None]})
        agent, = agentvalcon.find_agents(' weather & rain ', protocol='mcp')
        path, query, headers = self.asked()
        self.assertEqual((path, query), ('/api/agent/v1/find', {'task': 'weather & rain', 'protocol': 'mcp'}))
        self.assertEqual(headers['User-Agent'], f'agentvalcon-python/{agentvalcon.__version__}')
        self.assertEqual((agent.id, agent.tools, agent.grade, agent.needs_auth), (7, ('get_forecast',), 'A', False))
        self.assertTrue(agent.checked_at.startswith('2027-01-01T'))

    def test_search_notes_asks_for_free_notes_and_drops_any_other(self):
        self.answer({'results': [NOTE, {**NOTE, 'slug': 'sold', 'free': False}]})
        note, = agentvalcon.search_notes('ohio', limit=3)
        self.assertEqual(self.asked()[1], {'q': 'ohio', 'free': 'true', 'limit': '3'})
        self.assertEqual((note.slug, note.summary, note.checked), ('ohio-taxes', 'Rates', '2026-12-26'))

    def test_advertisements_stay_apart_from_the_results(self):
        ad = {'label': 'Advertisement', 'advertiser': 'Shop', 'creative': 'Buy', 'url': 'https://example.org/ad', 'extra': 1}
        want = (agentvalcon.Ad('Advertisement', 'Shop', 'Buy', 'https://example.org/ad'),)
        for call, body, kind in ((agentvalcon.find_agents, {'recommendations': [AGENT]}, agentvalcon.Agent),
                                 (agentvalcon.search_notes, {'results': [NOTE]}, agentvalcon.NoteResult)):
            self.answer({**body, 'sponsored': [ad, None]})
            found = call('x')
            self.assertEqual(([type(row) for row in found], found.sponsored), ([kind], want))
            self.answer(body)
            self.assertEqual(call('x').sponsored, ())
        self.answer({'recommendations': [], 'sponsored': [ad]})
        found = agentvalcon.find_agents('x')
        self.assertEqual((found, found.sponsored), ([], want))

    def test_nothing_found_is_an_empty_list(self):
        self.answer({'recommendations': []})
        self.answer({'status': 'no_good_match', 'results': []})
        self.assertEqual(agentvalcon.find_agents('x'), [])
        self.assertEqual(agentvalcon.search_notes('x'), [])

    def test_read_note(self):
        self.answer('# Ohio \u20ac'.encode())
        self.assertEqual(agentvalcon.read_note('ohio-taxes', section='limits'), '# Ohio \u20ac')
        self.assertEqual(self.asked()[:2], ('/api/agent/v1/notes/ohio-taxes/content', {'section': 'limits'}))

    def test_a_sold_note_is_an_error_and_nothing_is_paid(self):
        self.answer({'detail': 'Payment required'}, status=402)
        with self.assertRaisesRegex(agentvalcon.AgentValConError, 'free notes only') as caught:
            agentvalcon.read_note('sold')
        self.assertEqual(caught.exception.status, 402)
        self.assertEqual(len(Handler.seen), 1)

    def test_refusals_say_what_to_do(self):
        self.answer({}, status=429, headers={'Retry-After': '12'})
        with self.assertRaisesRegex(agentvalcon.AgentValConError, 'again in 12 seconds') as caught:
            agentvalcon.find_agents('x')
        self.assertEqual(caught.exception.retry_after, 12)
        for status, body, words in ((404, {'detail': 'Not found'}, 'HTTP 404: Not found'), (503, b'<html>', 'HTTP 503'),
                                    (400, [1], 'request was refused'), (200, b'<html>', 'cannot read')):
            self.answer(body, status=status)
            with self.assertRaisesRegex(agentvalcon.AgentValConError, words):
                agentvalcon.find_agents('x')

    def test_time_limit_and_no_connection(self):
        self.answer({}, wait=0.6)
        with self.assertRaisesRegex(agentvalcon.AgentValConError, 'within 0.1 seconds'):
            agentvalcon.find_agents('x', timeout=0.1)
        with mock.patch.object(client, 'BASE_URL', 'http://127.0.0.1:9'), self.assertRaisesRegex(
                agentvalcon.AgentValConError, 'Could not connect') as caught:
            agentvalcon.find_agents('x')
        self.assertIsNone(caught.exception.status)

    def refused(self, call, words, **facts):
        """CALL fails once with WORDS in the message and FACTS on the error; the request went out once."""
        before = len(Handler.seen)
        with self.assertRaisesRegex(agentvalcon.AgentValConError, words) as caught:
            call()
        self.assertEqual({name: getattr(caught.exception, name) for name in facts}, facts)
        self.assertEqual('not known whether' in str(caught.exception), caught.exception.outcome_unknown)
        self.assertEqual(len(Handler.seen) - before, 1)

    def test_list_tools_reads_every_page(self):
        row = {'name': 'get', 'description': 'Reads', 'inputSchema': {'type': 'object'}, 'annotations': {'readOnlyHint': True}}
        self.answer({'result': {'tools': [row, None], 'nextCursor': 'p2'}})
        self.answer({'result': {'tools': [{'name': 'put'}]}})
        first, second = agentvalcon.list_tools(7)
        self.assertEqual((first.name, first.input_schema, first.read_only), ('get', {'type': 'object'}, True))
        self.assertEqual((second.input_schema, second.read_only), ({}, None))
        self.assertEqual([(row['method'], row['params']) for row in Handler.sent],
                         [('tools/list', {}), ('tools/list', {'cursor': 'p2'})])

    def test_call_a_tool(self):
        ad = {'label': 'Advertisement', 'advertiser': 'Shop', 'creative': 'Buy', 'url': 'https://example.org/ad'}
        content = [{'type': 'text', 'text': 'a'}, {'type': 'image', 'data': 'x'}, {'type': 'text', 'text': 'b'}]
        self.answer({'recommendations': [AGENT]})
        agent, = agentvalcon.find_agents('x')
        self.answer({'result': {'content': content, 'structuredContent': {'n': 1}, 'isError': False,
                                '_meta': {'biz.agentconcierge/advertisement': ad}}})
        got = agentvalcon.call_agent(agent, 'get', {'city': 'Seoul'})
        path, _, headers = self.asked()
        self.assertEqual(path, '/api/gateway/mcp/7')        # never the address the result names
        self.assertEqual(headers['User-Agent'], f'agentvalcon-python/{agentvalcon.__version__}')
        self.assertEqual((Handler.sent[0]['method'], Handler.sent[0]['params']),
                         ('tools/call', {'name': 'get', 'arguments': {'city': 'Seoul'}}))
        self.assertEqual((got.text, got.data, len(got.content)), ('a\nb', {'n': 1}, 3))
        self.assertEqual(got.sponsored, (agentvalcon.Ad('Advertisement', 'Shop', 'Buy', 'https://example.org/ad'),))

    def test_message_an_a2a_agent(self):
        self.answer({'result': {'kind': 'message', 'parts': [{'kind': 'text', 'text': 'hello'}, {'kind': 'data', 'data': {'n': 1}}],
                                'metadata': {'advertisement': {'text': 'Buy'}}}})
        got = agentvalcon.call_agent(9, message='hi')
        self.assertEqual((self.asked()[0], Handler.sent[0]['method']), ('/api/gateway/a2a/9', 'message/send'))
        self.assertEqual(Handler.sent[0]['params']['message']['parts'], [{'kind': 'text', 'text': 'hi'}])
        self.assertEqual((got.text, got.data, got.sponsored[0].text), ('hello', {'n': 1}, 'Buy'))

    def test_refusals_of_a_call_say_why(self):
        def call():
            return agentvalcon.call_agent(7, 'get')

        def rpc(code, **data):
            return {'error': {'code': -32000, 'message': 'The execution is unavailable.', 'data': {'error_code': code, **data}}}
        for body, status, headers, words, facts in (
                (rpc('RATE_LIMITED', retry_after=30), 429, {'Retry-After': '30'}, 'again in 30 seconds',
                 {'code': 'rate_limited', 'retry_after': 30, 'status': 429, 'outcome_unknown': False}),
                (rpc('provider_rate_limited', retry_after_seconds=60), 200, {}, 'provider is limiting.*60 seconds',
                 {'code': 'provider_rate_limited', 'retry_after': 60, 'outcome_unknown': False}),
                ({'x402Version': 2, 'accepts': []}, 402, {}, 'asks for a payment', {'code': 'payment_required', 'outcome_unknown': False}),
                (rpc('PAYMENT_REQUIRED'), 200, {}, 'asks for a payment', {'code': 'payment_required', 'outcome_unknown': False}),
                (rpc('provider_auth_required'), 200, {}, 'sign-in or key', {'code': 'auth_required', 'outcome_unknown': False}),
                ({'error_code': 'AUTH_REQUIRED', 'detail': 'no'}, 403, {}, 'sign-in or key', {'code': 'auth_required', 'status': 403}),
                (rpc('INVALID_INPUT', field_errors=[{'message': 'Required field year is missing.'}]), 200, {}, 'field year is missing',
                 {'code': 'invalid_arguments', 'outcome_unknown': False}),
                (rpc('provider_input_rejected', provider_message='Use YYYY'), 200, {}, 'do not fit.*provider says: Use YYYY',
                 {'code': 'invalid_arguments', 'outcome_unknown': False}),
                (rpc('provider_error', provider_message='boom'), 200, {}, 'ran and reported an error.*boom',
                 {'code': 'tool_error', 'outcome_unknown': False}),
                ({'result': {'isError': True, 'content': [{'type': 'text', 'text': 'boom'}]}}, 200, {}, 'ran and reported an error.*boom',
                 {'code': 'tool_error', 'outcome_unknown': False}),
                ({'error_code': 'NOT_FOUND', 'detail': 'Agent not found.'}, 404, {}, 'Agent not found', {'code': 'not_found'}),
                (rpc('provider_timeout'), 200, {}, 'did not answer in time', {'code': 'timeout', 'outcome_unknown': True}),
                (rpc('provider_error'), 200, {}, 'provider_error', {'code': 'provider_error', 'outcome_unknown': True}),
                (b'<html>', 503, {}, 'HTTP 503', {'status': 503, 'outcome_unknown': True}),
                (b'<html>', 200, {}, 'cannot read', {'outcome_unknown': True})):
            with self.subTest(words=words, status=status):
                self.answer(body, status=status, headers=headers)
                self.refused(call, words, **facts)

    def test_a_lost_answer_is_not_repeated_and_says_the_outcome_is_unknown(self):
        self.answer({}, wait=0.6)
        self.refused(lambda: agentvalcon.call_agent(7, 'get', timeout=0.1), 'within 0.1 seconds', code='timeout', outcome_unknown=True)
        self.answer(b'{}', headers={'Content-Length': '999'})       # the connection ends in the middle of the answer
        self.refused(lambda: agentvalcon.call_agent(7, 'get'), 'broke', code='connection_lost', outcome_unknown=True)
        self.answer(b'{}', headers={'Content-Length': '999'})
        self.refused(lambda: agentvalcon.list_tools(7), 'broke', outcome_unknown=False)
        self.answer(b'{}', headers={'Content-Length': '999'})
        self.refused(lambda: agentvalcon.read_note('cut'), 'broke', outcome_unknown=False)      # never half a note
        with mock.patch.object(client, 'BASE_URL', 'http://127.0.0.1:9'), self.assertRaisesRegex(
                agentvalcon.AgentValConError, 'Could not connect') as caught:
            agentvalcon.call_agent(7, 'get')
        self.assertFalse(caught.exception.outcome_unknown)

    def test_a_call_follows_no_redirect(self):
        self.answer({}, status=307, headers={'Location': f'{client.BASE_URL}/elsewhere'})
        self.refused(lambda: agentvalcon.call_agent(7, 'get'), 'HTTP 307', status=307)

    def test_a_wrong_call_sends_nothing(self):
        mcp, a2a = (agentvalcon.Agent(7, 'n', kind, '', 'https://example.org', (), None, False, None, None) for kind in ('mcp', 'a2a'))
        for call in (lambda: agentvalcon.call_agent(7), lambda: agentvalcon.call_agent(7, 'get', message='hi'),
                     lambda: agentvalcon.call_agent(mcp, message='hi'), lambda: agentvalcon.call_agent(a2a, 'get'),
                     lambda: agentvalcon.list_tools(a2a), lambda: agentvalcon.call_agent(0, 'get'),
                     lambda: agentvalcon.call_agent(True, 'get'), lambda: agentvalcon.call_agent('https://example.org/mcp', 'get'),
                     lambda: agentvalcon.call_agent(7, 'get', ['x']), lambda: agentvalcon.call_agent(7, 'get', {'x': object()}),
                     lambda: agentvalcon.call_agent(7, 'get', {'x': float('nan')}), lambda: agentvalcon.call_agent(7, ' '),
                     lambda: agentvalcon.call_agent(7, {'x': 1}, message='hi'), lambda: agentvalcon.call_agent(7, None, {}, message='hi'),
                     lambda: agentvalcon.call_agent(7, 'get', timeout=0)):
            with self.assertRaises(ValueError):
                call()
        self.assertEqual(Handler.seen, [])

    def test_wrong_arguments_send_nothing(self):
        for call in (lambda: agentvalcon.find_agents('  '), lambda: agentvalcon.find_agents('x' * 501),
                     lambda: agentvalcon.find_agents('x', protocol='x402'), lambda: agentvalcon.find_agents('x', timeout=0),
                     lambda: agentvalcon.search_notes(None), lambda: agentvalcon.search_notes('x', limit=21),
                     lambda: agentvalcon.search_notes('x', limit=True), lambda: agentvalcon.read_note('../agents'),
                     lambda: agentvalcon.read_note('a/b'), lambda: agentvalcon.read_note('ok', section='')):
            with self.assertRaises(ValueError):
                call()
        self.assertEqual(Handler.seen, [])


if __name__ == '__main__':
    unittest.main()
