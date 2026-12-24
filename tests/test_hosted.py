# Copyright (c) 2026 Lucas Van De Weerd. MIT.
import http.client
import importlib.util
import io
import json
import sys
import threading
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import HTTPServer
from pathlib import Path
from unittest import mock

PAGES = 'https://gitguy268.github.io'


class FakeSearXNG:
    """Stands in for searx.webapp.app, which CI does not install."""
    asked = None
    answer = {'results': [{'url': 'https://example.com/', 'title': 'Hi'}, {'url': 'javascript:alert(1)'}]}

    def test_client(self):
        return self

    def get(self, path, query_string):
        type(self).asked = query_string
        return types.SimpleNamespace(get_json=lambda: self.answer)


class Hosted(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fake = types.ModuleType('searx')
        fake.webapp = types.ModuleType('searx.webapp')
        fake.webapp.app = FakeSearXNG()
        spec = importlib.util.spec_from_file_location('hosted', Path(__file__).parent.parent / 'api' / 'search.py')
        cls.module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {'searx': fake, 'searx.webapp': fake.webapp}), mock.patch('logging.disable'):
            spec.loader.exec_module(cls.module)
        cls.server = HTTPServer(('127.0.0.1', 0), cls.module.handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def ask(self, body, origin=PAGES, method='POST', path='/api/search'):
        FakeSearXNG.asked = None
        link = http.client.HTTPConnection(*self.server.server_address)
        link.request(method, path, body, {'Origin': origin} if origin else {})
        reply = link.getresponse()
        data = reply.read()
        link.close()
        return reply, data

    def test_only_the_search_is_forwarded(self):
        reply, data = self.ask('q=cats&engines=x')
        self.assertEqual(reply.status, 200)
        self.assertEqual(FakeSearXNG.asked, {'q': 'cats', 'pageno': 1, 'categories': 'general', 'format': 'json'})
        self.assertEqual([r['url'] for r in json.loads(data)['results']], ['https://example.com/'])
        self.assertEqual(reply.getheader('Access-Control-Allow-Origin'), PAGES)
        self.assertEqual(reply.getheader('Cache-Control'), 'no-store')
        self.assertIsNone(reply.getheader('Set-Cookie'))

    def test_own_origin_is_allowed(self):
        host, port = self.server.server_address
        self.assertEqual(self.ask('q=cats', f'https://{host}:{port}')[0].status, 200)

    def test_other_sites_are_refused(self):
        for origin in ('https://example.com', 'https://gitguy268.github.io.example.com', 'null', None):
            reply, _ = self.ask('q=cats', origin)
            self.assertEqual(reply.status, 403, origin)
            self.assertIsNone(FakeSearXNG.asked)

    def test_search_in_the_address_is_refused(self):
        self.assertEqual(self.ask(None, method='GET', path='/api/search?q=cats')[0].status, 501)
        self.assertEqual(self.ask('', path='/api/search?q=cats')[0].status, 400)
        self.assertIsNone(FakeSearXNG.asked)

    def test_long_body_is_refused(self):
        self.assertEqual(self.ask('q=' + 'a' * 5000)[0].status, 413)

    def test_failure_prints_nothing(self):
        out = io.StringIO()
        with mock.patch.object(FakeSearXNG, 'get', side_effect=RuntimeError('secret words')):
            with redirect_stderr(out), redirect_stdout(out):
                reply, data = self.ask('q=secret+words')
        self.assertEqual(reply.status, 502)
        self.assertNotIn(b'secret', data)
        self.assertEqual(out.getvalue(), '')

    def test_vercel_finds_no_app(self):
        # Vercel serves a module-level `app`, which would publish SearXNG's own pages.
        self.assertFalse(hasattr(self.module, 'app'))


if __name__ == '__main__':
    unittest.main()
