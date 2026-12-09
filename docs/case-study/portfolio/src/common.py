"""Shared browser helpers for the portfolio: every date, time and version is hidden before a frame is taken."""
import base64
import hashlib
import hmac
import os
import struct
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(f'{HERE}/../../../..')
IMG, RAW = f'{HERE}/../img', f'{HERE}/../raw'
SITE = 'http://127.0.0.1:8070'
CHROME = '/usr/bin/chromium-browser'
for folder in (IMG, RAW):
    os.makedirs(folder, exist_ok=True)
ENV = dict(line.strip().split('=', 1) for line in open(f'{ROOT}/.env') if '=' in line and not line.startswith('#'))

# Runs before any page script: text nodes, inputs and canvas labels (charts) lose dates, times and version numbers.
HIDE_DATES = r"""
(() => {
  const months = 'янв|фев|мар|апр|мая|май|июн|июл|авг|сен|окт|ноя|дек|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec';
  const patterns = [
    /\b\d{4}-\d{2}-\d{2}([T ,]+\d{2}:\d{2}(:\d{2})?(\.\d+)?Z?)?/g, /(?<![\d.])\d{1,2}[./]\d{1,2}[./]\d{2,4}(?!\.\d)(,? +\d{2}:\d{2}(:\d{2})?)?/g,
    new RegExp('\\b\\d{1,2} (' + months + ')[а-яa-z]*\\.?( \\d{4})?( г\\.?)?', 'gi'),
    new RegExp('\\b(' + months + ')[а-яa-z]*\\.? \\d{1,2}(, \\d{4})?\\b', 'gi'),
    /\b\d{2}:\d{2}(:\d{2})?( [AP]M)?\b/g, /\b[0-3]\d\.[01]\d\b(?!\.?\d| ?₽)/g, /\b20[12]\d\b/g, /(?<![\d.])v?\d+\.\d+\.\d+(?![\d.])/g, /\b\d+ (seconds?|minutes?|hours?|days?) ago\b/gi,
  ];
  const keep = /Пн(?![а-я])|Вс(?![а-я])|Mon(?![a-z])|الإثنين|الاثنين|24\/7/;                 // office hours are not dates
  const clean = (text) => keep.test(text) ? text : patterns.reduce((t, p) => t.replace(p, ''), text);
  const skip = new Set(['SCRIPT', 'STYLE', 'TEXTAREA']);
  const blank = [];
  const walk = (root) => {
    const it = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    while (it.nextNode()) {
      const n = it.currentNode;
      if (n.parentNode && skip.has(n.parentNode.nodeName)) continue;
      const c = clean(n.data);
      if (c !== n.data) { n.data = c; if (!c.trim()) blank.push(n.parentNode); }
    }
  };
  // a label or a table column left without its date is hidden too
  const tidy = (el) => {
    const line = el && el.closest('p'), icon = el && el.querySelector(':scope > .bi-clock, :scope > .bi-calendar-event');
    if (icon) icon.style.display = 'none';
    const label = line && line.querySelector('strong');
    if (label && line.textContent.trim() === label.textContent.trim()) line.style.display = 'none';
    const cell = el && el.closest('td'), table = cell && cell.closest('table');
    if (!table || el.closest('a')) return;
    const column = [...table.rows].map((r) => r.cells[cell.cellIndex]).filter(Boolean);
    if (column.slice(1).every((c) => !clean(c.textContent).replace('—', '').trim())) column.forEach((c) => { c.style.display = 'none'; });
  };
  const settle = () => {
    if (document.readyState === 'loading') return;        // rows that are still arriving decide about a column
    blank.splice(0).forEach(tidy);
  };
  const hide = new CSSStyleSheet();
  hide.replaceSync('input:is([type=date],[type=datetime-local],[type=month],[type=time]),select[name=year]{color:transparent!important}');
  document.adoptedStyleSheets = [hide];
  // works from the first byte: no frame may show a date, even while the page loads
  new MutationObserver((list) => {
    list.forEach((m) => {
      if (m.type === 'characterData') { const c = clean(m.target.data); if (c !== m.target.data) m.target.data = c; }
      m.addedNodes.forEach((n) => n.nodeType === 3 ? n.parentNode && !skip.has(n.parentNode.nodeName) && walk(n.parentNode) : n.nodeType === 1 && walk(n));
    });
    settle();
  }).observe(document, { childList: true, subtree: true, characterData: true });
  document.addEventListener('DOMContentLoaded', settle);
  for (const name of ['fillText', 'strokeText']) {
    const draw = CanvasRenderingContext2D.prototype[name];
    CanvasRenderingContext2D.prototype[name] = function (text, ...rest) { return draw.call(this, clean(String(text)), ...rest); };
  }
  try { localStorage.setItem('glagol-cookie-choice', 'ok'); } catch {}
})();
"""


def totp(secret, shift=0):
    key = base64.b32decode(secret + '=' * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack('>Q', int(time.time()) // 30 + shift), hashlib.sha1).digest()
    at = digest[-1] & 15
    return f'{(struct.unpack(">I", digest[at:at + 4])[0] & 0x7fffffff) % 10 ** 6:06d}'


STATE = os.environ.get('PORTFOLIO_STATE', os.path.join(tempfile.gettempdir(), 'glagol-portfolio'))   # sessions, never in the project
os.makedirs(STATE, exist_ok=True)
PASSWORD = ENV['LOADTEST_STAFF_PASSWORD']      # public password of the local demo accounts
CUSTOMER = '+1 202 555 0143'


def watch(page, problems):
    """Any server error, failed request or script error fails the run: nothing broken may reach the portfolio."""
    page.on('console', lambda m: problems.append(f'{page.url} console: {m.text}') if m.type == 'error' else None)
    page.on('pageerror', lambda e: problems.append(f'{page.url} script: {e}'))
    page.on('response', lambda r: problems.append(f'{r.status} {r.url}') if r.status >= 400 else None)


def language(page, code):
    page.goto(f'{SITE}/about')
    page.evaluate("""(code) => fetch('/language', {method: 'POST', body: new URLSearchParams({language: code, next: '/about'})})""", code)


def sign_in(context, user, lang='ru'):
    """Signs in a demo account (with its second step) and returns the page."""
    page = context.new_page()
    language(page, lang)
    page.goto(f'{SITE}/login')
    page.fill('#identifier', user)
    page.fill('#password', PASSWORD)
    page.press('#password', 'Enter')
    page.wait_for_load_state('networkidle')
    secret_file = f'{STATE}/{user}.totp'
    if '/security/setup' in page.url:
        secret = page.inner_text('.mfa-secret code').replace(' ', '')
        with open(secret_file, 'w') as f:
            f.write(secret)
        page.fill('#code', totp(secret))
        page.click('.auth-submit')
        page.wait_for_load_state('networkidle')
    elif '/security/verify' in page.url:
        secret = open(secret_file).read()
        time.sleep(31 - time.time() % 30)      # a code is accepted once
        page.fill('#code', totp(secret))
        page.click('.auth-submit')
        page.wait_for_load_state('networkidle')
    return page
