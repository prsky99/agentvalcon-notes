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

    def log_message(self, *args):
        pass


class ClientTest(unittest.TestCase):
    def setUp(self):
        Handler.answers, Handler.seen = [], []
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
