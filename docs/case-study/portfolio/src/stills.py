"""Still screenshots for the portfolio pictures: python stills.py ru|en (after the scenes of record.py)."""
import os
import subprocess
import sys

from common import CHROME, CUSTOMER, HIDE_DATES, IMG, PASSWORD, SITE, STATE, language, totp, watch
from playwright.sync_api import sync_playwright
from record import LANG, app_sign_in, saved, tab

order = saved()['order']
PAGES = [('site', None, '/'), ('arabic', None, '/'), ('order', CUSTOMER, f'/view_request/{order}'), ('board', 'office-manager', '/staff/board'),
         ('crm', 'office-manager', '/staff/customers/8'), ('leads', 'office-manager', '/staff/leads'), ('admin', 'office-admin', '/admin/'), ('reports', 'office-admin', '/admin/reports'),
         ('finance', 'office-admin', '/review_transactions')]
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME, args=[f'--lang={LANG}'], env={**os.environ, 'LANGUAGE': LANG})
    problems = []
    for name, user, path in PAGES:
        context = browser.new_context(viewport={'width': 1760, 'height': 1100} if name == 'order' else {'width': 1440, 'height': 900}, device_scale_factor=1.25, storage_state=f'{STATE}/{user}.json' if user else None)
        page = context.new_page()
        language(page, 'ar' if name == 'arabic' else LANG)
        page.close()
        context.add_init_script(HIDE_DATES)
        page = context.new_page()
        watch(page, problems)
        page.goto(SITE + path)
        page.wait_for_load_state('networkidle')
        if name == 'order':                     # the payment, the files and the stages are lower on the page
            page.locator('#track-title').evaluate("e => e.parentElement.scrollIntoView({block: 'end', behavior: 'instant'})")
        page.wait_for_timeout(1500)
        page.screenshot(path=f'{IMG}/{name}-{LANG}.png')
        context.close()
    # two-step login: set-up, recovery codes, the check at the next sign-in
    subprocess.run(['docker', 'exec', '-i', 'glagol-web-1', 'flask', 'reset-2fa'], input=b'office-demo\n', check=True, capture_output=True)
    secret = ''
    for step in (1, 3):
        context = browser.new_context(viewport={'width': 900, 'height': 1000}, device_scale_factor=2)
        context.add_init_script(HIDE_DATES)
        page = context.new_page()
        language(page, LANG)
        page.goto(f'{SITE}/login')
        page.fill('#identifier', 'office-demo')
        page.fill('#password', PASSWORD)
        page.press('#password', 'Enter')
        page.wait_for_load_state('networkidle')
        page.wait_for_timeout(900)
        page.locator('.office-auth').screenshot(path=f'{IMG}/2fa-{step}-{LANG}.png')
        if step == 1:
            secret = page.inner_text('.mfa-secret code').replace(' ', '')
            page.fill('#code', totp(secret))
            page.click('.auth-submit')
            page.wait_for_load_state('networkidle')
            page.wait_for_timeout(900)
            page.locator('.office-auth').screenshot(path=f'{IMG}/2fa-2-{LANG}.png')
        context.close()
    phone = browser.new_context(viewport={'width': 390, 'height': 800}, device_scale_factor=2, is_mobile=True, has_touch=True,
                                locale='ru-RU' if LANG == 'ru' else 'en-US')
    phone.add_init_script(HIDE_DATES)
    page = phone.new_page()
    watch(page, problems)
    page.goto('http://localhost:8081/')
    page.wait_for_timeout(1800)
    page.screenshot(path=f'{IMG}/app-1-{LANG}.png')
    app_sign_in(page)
    page.screenshot(path=f'{IMG}/app-2-{LANG}.png')
    page.get_by_text(str(order)).first.click()
    page.wait_for_timeout(2500)
    page.screenshot(path=f'{IMG}/app-3-{LANG}.png')
    tab(page, {'ru': 'Новый заказ', 'en': 'New order'}[LANG])
    page.screenshot(path=f'{IMG}/app-4-{LANG}.png')
    browser.close()
    if problems:
        sys.exit(f'problems: {problems}')
