// Copyright (c) 2026 Lucas Van De Weerd. MIT.
import { createLiquidGlass } from './vendor/liquid-glass-web/liquid-glass.js';
import { answerPrompt, citedParts } from './answer.js';
import { paintDesktop } from './wallpaper.js';

const $ = (id) => document.getElementById(id);
const local = ['127.0.0.1', 'localhost'].includes(location.hostname);
const API = location.hostname.endsWith('.github.io') ? 'https://retrofind.vercel.app/api/search' : '/api/search';
let params = new URLSearchParams(local ? location.search : '');
// Hosted only: searches live in this tab's memory. The browser history gets just their number.
const visited = [];

function showError(text) {
  $('errorText').textContent = text;
  if (!$('error').open) $('error').showModal();
}

function element(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

const ink = { R: 'blue', e: 'red', t: 'yellow', r: 'blue', o: 'yellow', f: 'red', i: 'blue', n: 'yellow', d: 'green' };
const letter = (c) => element('span', { className: `logo ${ink[c]}`, textContent: c });

async function showAnswer(query, results) {
  const hits = results.filter(r => r.content.trim()).slice(0, 5);
  if (!hits.length) return;
  const box = element('p', { className: 'answer', role: 'status', textContent: 'Reading results locally…' });
  $('notes').prepend(box);
  try {
    const response = await fetch('/api/answer', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(answerPrompt(query, hits)),
    });
    if (!response.ok) throw new Error();
    const { answer } = await response.json();
    box.replaceChildren(element('b', { textContent: 'LvW-Answer · ' }),
      ...citedParts(answer, hits).map(p => typeof p === 'string' ? p :
        element('a', { textContent: p.text, title: p.hit.title, href: p.hit.url })));
  } catch {
    box.textContent = 'Local answer unavailable. Check that llama-server is running.';
  }
}

function searchLink(next, props, ...children) {
  const open = (event) => {
    event.preventDefault();
    go(next);
  };
  return element('a', local ? { href: `/search?${next}`, ...props } : { href: './', onclick: open, ...props }, ...children);
}

// Results pass through slim() in server.py, which keeps only http(s) links. Text is never parsed as HTML.
function renderResults(data, page, seconds) {
  const query = params.get('q');
  $('summary').replaceChildren(
    'Searched the web for ',
    element('b', { textContent: query }),
    data.results.length
      ? `. Page ${page}, ${data.results.length} results. Search took ${seconds} seconds.`
      : `. No ${page > 1 ? 'more ' : ''}results.`,
  );
  const link = (text) => {
    const next = new URLSearchParams(params);
    next.set('q', text);
    next.delete('pageno');
    return searchLink(next, { textContent: text });
  };
  const notes = [
    ...data.answers.map((a) => element('p', { className: 'answer', textContent: a })),
    ...[...data.corrections, ...data.suggestions].slice(0, 5).map((s) => element('p', {}, 'Did you mean: ', link(s))),
  ];
  $('notes').replaceChildren(...notes);
  if (data.localAnswer) showAnswer(query, data.results);
  $('list').replaceChildren(
    ...data.results.map((r) =>
      element(
        'li',
        {},
        element('a', { href: r.url, textContent: r.title }),
        r.content ? element('p', { className: 'snippet', textContent: r.content }) : '',
        element('span', { className: 'url', textContent: r.url.replace(/^https?:\/\//, '') }),
        element('span', { className: 'engine', textContent: ` - ${r.engines.join(', ')}` }),
      ),
    ),
  );
  // We never learn the total, so offer four pages past this one while results keep coming.
  const last = data.results.length ? page + 4 : page;
  const pages = [];
  for (let n = Math.max(1, last - 9); n <= last; n++) {
    const next = new URLSearchParams(params);
    next.set('pageno', n);
    const o = [letter('o'), element('span', { className: 'num', textContent: n })];
    pages.push(n === page ? element('b', {}, ...o) : searchLink(next, { ariaLabel: `Page ${n}` }, ...o));
  }
  $('pager').replaceChildren(...[...'Retr'].map(letter), ...pages, ...[...'find'].map(letter));
}

async function search() {
  const asked = params;
  const page = Math.max(1, parseInt(params.get('pageno'), 10) || 1);
  const query = params.get('q') || '';
  $('home').hidden = true;
  $('results').hidden = false;
  $('q').value = query;
  $('category').value = params.get('categories') || 'general';
  document.title = 'Retrofind Search';
  $('windowTitle').textContent = `Retrofind Search: ${query}`;
  $('status').textContent = 'Opening page…';
  $('summary').textContent = 'Searching…';
  for (const id of ['notes', 'list', 'pager']) $(id).replaceChildren();
  const started = performance.now();
  let data;
  try {
    const body = new URLSearchParams({ q: query, pageno: page, categories: $('category').value });
    const reply = await (local
      ? fetch(`${API}?${body}`)
      : fetch(API, { method: 'POST', body, credentials: 'omit', cache: 'no-store' }));
    data = await reply.json();
    if (params !== asked) return; // a newer search replaced this one
    if (!reply.ok) throw new Error(data.error);
  } catch (error) {
    if (params !== asked) return;
    $('summary').textContent = 'The page cannot be displayed.';
    $('status').textContent = 'Error';
    showError(
      local
        ? `${error.message || 'Retrofind cannot reach SearXNG.'} Double-click start.command in the Retrofind folder.`
        : error.message || 'Retrofind cannot reach its search server.',
    );
    return;
  }
  if (params.has('lucky') && data.results.length) return location.replace(data.results[0].url);
  params.delete('lucky'); // or every pager and suggestion link would jump too
  renderResults(data, page, ((performance.now() - started) / 1000).toFixed(2));
  $('status').textContent = 'Done';
}

function show(next) {
  params = next ?? new URLSearchParams();
  if (params.get('q')?.trim()) return search();
  $('results').hidden = true;
  $('home').hidden = false;
  document.title = $('windowTitle').textContent = 'Retrofind';
  $('status').textContent = 'Done';
}

function go(next) {
  const index = (history.state ?? 0) + 1;
  visited[index] = next;
  history.pushState(index, '');
  show(next);
}

function hosted() {
  addEventListener('popstate', (event) => show(visited[event.state]));
  addEventListener('submit', (event) => {
    if (event.target.closest('dialog')) return;
    event.preventDefault();
    const next = new URLSearchParams(new FormData(event.target, event.submitter));
    if (next.get('q').trim()) go(next);
  });
}

function windowControls() {
  const win = $('window'),
    task = $('task');
  const show = (visible) => {
    win.hidden = !visible;
    task.setAttribute('aria-pressed', String(visible));
  };
  $('minimize').onclick = $('close').onclick = () => show(false);
  task.onclick = () => show(win.hidden);
  $('maximize').onclick = () => win.classList.toggle('maximized');
  $('back').onclick = () => history.back();
  $('forward').onclick = () => history.forward();
  $('address').value = location.href;
  const tick = () => ($('clock').textContent = new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }));
  tick();
  setInterval(tick, 15000);
}

function glass() {
  const motion = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const surfaces = [
    ['.window', { refraction: 42, blur: 2, light: 40 }],
    ['.window > .titlebar', { refraction: 58, light: 70 }],
    ['.taskbar', { refraction: 58, light: 60 }],
    ['.start, .task', { refraction: 72, light: 70 }],
  ];
  for (const [selector, options] of surfaces) {
    for (const node of document.querySelectorAll(selector)) {
      try {
        createLiquidGlass(node, { radius: 0, pointer: !motion, ...options });
      } catch {
        // Without glass the chrome keeps its solid Win98 look.
      }
    }
  }
}

paintDesktop($('desktop'));
addEventListener('resize', () => paintDesktop($('desktop')));
windowControls();
glass();
for (const node of document.querySelectorAll('[data-on]')) node.hidden = node.dataset.on !== (local ? 'local' : 'hosted');
if (local) for (const form of document.querySelectorAll('.home-form, .top-form')) Object.assign(form, { action: '/search', method: 'get' });
else hosted();
if (params.get('q')?.trim()) search();
