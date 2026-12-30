#!/usr/bin/env python3
# Copyright (c) 2026 Lucas Van De Weerd. MIT.
"""Serve Retrofind's pages on localhost and pass searches to a local SearXNG."""
import argparse
import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

WEB = Path(__file__).resolve().parent / 'web'
CATEGORIES = {'general', 'news'}


def search_params(query):
    """The only parameters ever sent to SearXNG; None when there is nothing to search."""
    q = query.get('q', [''])[0].strip()[:400]
    if not q:
        return None
    try:
        pageno = min(50, max(1, int(query.get('pageno', ['1'])[0])))
    except ValueError:
        pageno = 1
    category = query.get('categories', ['general'])[0]
    return {
        'q': q,
        'pageno': pageno,
        'categories': category if category in CATEGORIES else 'general',
        'format': 'json',
    }


def safe_url(url):
    return isinstance(url, str) and urlsplit(url).scheme in ('http', 'https')


def slim(data):
    """Keep only text fields and http(s) links, so the page never gets a javascript: href."""
    texts = lambda items: [i if isinstance(i, str) else str(i.get('answer', '')) for i in items or []]
    return {
        'results': [
            {
                'title': str(r.get('title') or r['url']),
                'url': r['url'],
                'content': str(r.get('content') or ''),
                'engines': [str(e) for e in r.get('engines') or []],
            }
            for r in data.get('results', [])
            if safe_url(r.get('url'))
        ],
        'answers': [a for a in texts(data.get('answers')) if a],
        'corrections': texts(data.get('corrections')),
        'suggestions': texts(data.get('suggestions')),
    }


def local_answer(port, prompt):
    payload = json.dumps({
        'messages': [{'role': 'user', 'content': prompt}],
        'temperature': 0, 'max_tokens': 64, 'chat_template_kwargs': {'enable_thinking': False},
    }).encode()
    request = Request(f'http://127.0.0.1:{port}/v1/chat/completions', data=payload,
                      headers={'Content-Type': 'application/json'})
    with urlopen(request, timeout=45) as reply:
        answer = json.loads(reply.read(65536))['choices'][0]['message']['content']
    if not isinstance(answer, str):
        raise ValueError('Missing answer')
    return answer.strip()


class Handler(SimpleHTTPRequestHandler):
    answer_port = None
    searxng = 'http://127.0.0.1:8893'

    def send_json(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.path != '/api/answer' or not self.answer_port:
            return self.send_json(404, {})
        if (self.headers.get('Host') not in (f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}')
                or self.headers.get('Origin') != 'http://' + self.headers['Host']
                or self.headers.get_content_type() != 'application/json'):
            return self.send_json(403, {})
        try:
            length = int(self.headers.get('Content-Length', 0))
            if not 0 < length <= 16384:
                return self.send_json(413, {})
            prompt = json.loads(self.rfile.read(length))
            if not isinstance(prompt, str) or not 0 < len(prompt) <= 3000:
                return self.send_json(400, {})
        except ValueError:
            return self.send_json(400, {})
        try:
            answer = local_answer(self.answer_port, prompt)
        except (URLError, OSError, ValueError, KeyError, TypeError, IndexError):
            return self.send_json(502, {})
        self.send_json(200, {'answer': answer})

    def do_GET(self):
        url = urlsplit(self.path)
        query = parse_qs(url.query)
        if url.path == '/api/search':
            params = search_params(query)
            if params is None:
                return self.send_json(400, {'error': 'Type something to search for.'})
            try:
                with urlopen(f'{self.searxng}/search?{urlencode(params)}', timeout=20) as reply:
                    data = slim(json.load(reply))
                    if self.answer_port:
                        data['localAnswer'] = True
                    return self.send_json(200, data)
            except (URLError, OSError, ValueError):
                return self.send_json(502, {'error': 'Retrofind cannot reach SearXNG.'})
        if url.path == '/search':
            self.path = '/index.html'
        return super().do_GET()

    def end_headers(self):
        # Results link out to other sites; never tell them what was searched.
        self.send_header('Referrer-Policy', 'no-referrer')
        super().end_headers()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8898)
    parser.add_argument('--searxng', default=Handler.searxng)
    parser.add_argument('--answer-port', type=int, help='Local llama-server port for LvW-Answer')
    args = parser.parse_args()
    if args.answer_port is not None and not 1 <= args.answer_port <= 65535:
        parser.error('Invalid answer port')
    Handler.answer_port = args.answer_port
    Handler.searxng = args.searxng.rstrip('/')
    server = ThreadingHTTPServer(('127.0.0.1', args.port), partial(Handler, directory=str(WEB)))
    print(f'Retrofind: http://127.0.0.1:{args.port}/', flush=True)
    server.serve_forever()
