# Copyright (c) 2026 Lucas Van De Weerd. MIT.
"""Search for the hosted copy: SearXNG inside one Vercel function, keeping nothing."""
import json
import logging
import os
import secrets
import sys
import types
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from server import search_params, slim  # noqa: E402

PAGES = 'https://gitguy268.github.io'
MAX_BODY = 4096

# SearXNG's warnings contain the whole search URL, and Vercel keeps what a function prints.
logging.disable(logging.CRITICAL)
os.environ['SEARXNG_SETTINGS_PATH'] = str(ROOT / 'api' / 'settings.yml')
os.environ['SEARXNG_SECRET'] = secrets.token_hex(32)
# Without this SearXNG asks git for its version, and Vercel has no git.
sys.modules['searx.version_frozen'] = types.SimpleNamespace(
    VERSION_STRING='pinned', VERSION_TAG='pinned', DOCKER_TAG='',
    GIT_URL='https://github.com/searxng/searxng', GIT_BRANCH='master')
# Keep this as a module: Vercel would serve anything called `app` here instead of `handler`.
import searx.webapp  # noqa: E402


# shortcut: no rate limit, add a Vercel firewall rule if strangers start using this as their own API
class handler(BaseHTTPRequestHandler):
    """Takes searches as a POST body only, because request logs record addresses."""

    def send_json(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Vary', 'Origin')
        if self.headers.get('Origin') == PAGES:
            self.send_header('Access-Control-Allow-Origin', PAGES)
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        origin = self.headers.get('Origin', '')
        if origin != PAGES and urlsplit(origin).netloc != self.headers.get('Host'):
            return self.send_json(403, {'error': 'This search only answers the Retrofind page.'})
        length = self.headers.get('Content-Length', '')
        if not length.isdecimal() or int(length) > MAX_BODY:
            return self.send_json(413, {'error': 'That search is too long.'})
        params = search_params(parse_qs(self.rfile.read(int(length)).decode('utf-8', 'replace')))
        if params is None:
            return self.send_json(400, {'error': 'Type something to search for.'})
        try:
            reply = searx.webapp.app.test_client().get('/search', query_string=params)
            data = slim(reply.get_json())
        except Exception:  # a traceback would put the search in Vercel's log
            return self.send_json(502, {'error': 'The search engines did not answer. Try again in a moment.'})
        self.send_json(200, data)

    def log_message(self, *args):
        pass
