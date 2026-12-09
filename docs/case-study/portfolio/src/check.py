"""Open every page each role can reach from the menus, in each language; report anything broken."""
from urllib.parse import urlsplit

from common import CHROME, CUSTOMER, SITE, STATE, language, sign_in, watch
from playwright.sync_api import sync_playwright

START = {None: ['/'], CUSTOMER: ['/customer_dashboard'], 'office-demo': ['/staff/board'], 'office-admin': ['/admin/']}
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    for user, todo in START.items():
        context = browser.new_context(viewport={'width': 1600, 'height': 900})
        page = sign_in(context, user) if user else context.new_page()
        problems, seen, kinds, wide = [], set(), {}, []
        watch(page, problems)
        for lang in ('ru', 'en', 'ar'):
            language(page, lang)
            queue = list(todo)
            seen = set()
            kinds = {}
            while queue:
                path = queue.pop(0)
                kind = ''.join('#' if c.isdigit() else c for c in path.split('?')[0])
                if path in seen or kinds.get(kind, 0) >= 2 or any(x in path for x in ('export', '.csv', '.xlsx', '.pdf', 'logout', 'attachment', '/result')):
                    continue
                seen.add(path)
                kinds[kind] = kinds.get(kind, 0) + 1
                page.goto(SITE + path)
                page.wait_for_load_state('load')
                over = page.evaluate('document.documentElement.scrollWidth - innerWidth')
                if over > 1:
                    wide.append((lang, path, over))
                for href in page.eval_on_selector_all('a[href]', 'a => a.map(x => x.href)'):
                    u = urlsplit(href)
                    if u.netloc == urlsplit(SITE).netloc:
                        queue.append(u.path + (f'?{u.query}' if u.query else ''))
            print(user, lang, len(seen), 'pages')
        if user:
            context.storage_state(path=f'{STATE}/{user}.json')
        print('  PROBLEMS:', *sorted(set(problems)), sep='\n   ') if problems else print('  no problems')
        if wide:
            print('  WIDE:', wide[:10])
        context.close()
    browser.close()
