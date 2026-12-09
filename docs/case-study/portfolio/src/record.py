"""Record the live scenes of the demo video: python record.py ru|en [scene ...]. Stops on any error on screen."""
import json
import os
import re
import shutil
import subprocess
import sys

from common import CHROME, CUSTOMER, PASSWORD, RAW, SITE, STATE, HIDE_DATES, language, sign_in, totp, watch
from playwright.sync_api import sync_playwright

LANG = sys.argv[1]
W, H = 1600, 900
NOTARY = 'ترجمة موثّقة لدى كاتب العدل'            # service key in the catalogue, shown translated
ASK = {'ru': 'Нужно подать диплом в зарубежный университет', 'en': 'I need to submit my diploma to a university abroad'}
COMMENT = {'ru': 'Перевод доверенности для банка', 'en': 'Power of attorney translation for a bank'}
NOTE = {'ru': 'Постоянный клиент. Предпочитает связь по электронной почте.', 'en': 'Regular customer. Prefers to be contacted by e-mail.'}
CURSOR = """
addEventListener('DOMContentLoaded', () => {
  const c = document.createElement('div');
  Object.assign(c.style, {position: 'fixed', zIndex: 2147483647, width: '22px', height: '22px', borderRadius: '50%', left: '-50px',
    background: 'rgba(179,88,72,.45)', border: '2px solid #fff', boxShadow: '0 2px 8px rgba(0,0,0,.4)', pointerEvents: 'none',
    transform: 'translate(-50%,-50%)', transition: 'scale 120ms'});
  document.documentElement.append(c);
  addEventListener('mousemove', (e) => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px'; }, true);
  addEventListener('mousedown', () => { c.style.scale = '.7'; }, true);
  addEventListener('mouseup', () => { c.style.scale = '1'; }, true);
});"""


def scroll(page, total, steps=70, pause=18):
    for _ in range(steps):
        page.mouse.wheel(0, total / steps)
        page.wait_for_timeout(pause)


def visit(page, path, wait=1800):
    page.goto(SITE + path)
    page.wait_for_load_state('networkidle')
    page.wait_for_timeout(wait)


def press(page, selector, wait=900):
    target = page.locator(selector).first
    target.scroll_into_view_if_needed()
    box = target.bounding_box()
    page.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2, steps=18)
    page.wait_for_timeout(250)
    target.click()
    page.wait_for_load_state('networkidle')
    page.wait_for_timeout(wait)


def saved(**new):
    path = f'{STATE}/order-{LANG}.json'
    data = json.load(open(path)) if os.path.exists(path) else {}
    if new:
        data.update(new)
        json.dump(data, open(path, 'w'))
    return data


# ---- scenes -------------------------------------------------------------------------------------------------

def site(page):
    visit(page, '/', 2200)
    page.locator('#assistant').evaluate("e => e.scrollIntoView({behavior: 'smooth', block: 'center'})")
    page.wait_for_timeout(1300)
    press(page, '#assistantForm input', 300)
    page.keyboard.type(ASK[LANG], delay=55)
    press(page, '#assistantForm button', 400)
    page.wait_for_selector('.assistant-card')
    page.locator('#assistantAnswer').evaluate("e => e.scrollIntoView({behavior: 'smooth', block: 'center'})")
    page.wait_for_timeout(4200)
    page.locator('#catalog').evaluate("e => e.scrollIntoView({behavior: 'smooth'})")
    page.wait_for_timeout(1500)
    scroll(page, 1100, 90)
    page.wait_for_timeout(600)
    visit(page, '/services/notarised-translation', 1500)
    scroll(page, 600)
    visit(page, '/prices', 1200)
    scroll(page, 900)
    page.wait_for_timeout(700)


def order(page):
    visit(page, '/services', 1200)
    press(page, '.office-tools [data-order-open]', 900)
    page.select_option('#order-service', NOTARY)
    page.wait_for_timeout(1400)
    page.locator('#order-comment').scroll_into_view_if_needed()
    page.wait_for_timeout(700)
    page.click('#order-comment')
    page.keyboard.type(COMMENT[LANG], delay=45)
    page.set_input_files('#order-files', {'name': 'document.pdf', 'mimeType': 'application/pdf', 'buffer': b'%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF\n'})
    page.wait_for_timeout(700)
    page.check('#order-consent')
    page.wait_for_timeout(800)
    press(page, '#orderModal button[type=submit]', 1800)
    visit(page, '/customer_dashboard', 1500)
    ids = [int(x) for x in re.findall(r'/view_request/(\d+)', page.content())]
    saved(order=max(ids))
    visit(page, f'/view_request/{max(ids)}', 2400)


def twofa(page):
    visit(page, '/login', 900)
    page.click('#identifier')
    page.keyboard.type('office-manager', delay=45)
    page.click('#password')
    page.keyboard.type(PASSWORD, delay=45)
    press(page, '.auth-submit', 2800)
    secret = page.inner_text('.mfa-secret code').replace(' ', '')
    open(f'{STATE}/office-manager.totp', 'w').write(secret)
    page.click('#code')
    page.keyboard.type(totp(secret), delay=150)
    press(page, '.auth-submit', 3500)
    page.context.storage_state(path=f'{STATE}/office-manager.json')


def staff(page):
    number = saved()['order']
    visit(page, '/staff/board', 2600)
    scroll(page, 350, 40)
    page.wait_for_timeout(500)
    press(page, f'a.board-card[href$="/{number}"]', 2200)
    visit(page, f'/create_transaction_from_request/{number}', 1300)
    page.locator('#total').scroll_into_view_if_needed()
    page.wait_for_timeout(2600)
    page.select_option('#payment_timing', 'after')
    press(page, '.office-main form[action*="save_transaction"] button[type=submit]', 2200)


def accept(page):
    visit(page, f'/view_request/{saved()["order"]}', 2600)
    press(page, 'form[action*="accept-quote"] .btn-primary', 3200)


def crm(page):
    visit(page, '/staff/customers', 2400)
    press(page, 'a[href*="kind=debt"]', 2000)
    page.click('input[name=q]')
    page.keyboard.type(CUSTOMER, delay=45)
    press(page, '.filter-row button[type=submit]', 1800)
    press(page, 'table a[href*="/staff/customers/"]', 2400)
    saved(customer=page.url.replace(SITE, ''))
    page.click('input[name=name]')
    page.keyboard.type({'ru': 'Постоянный', 'en': 'Regular'}[LANG], delay=45)
    press(page, 'form[action*="/tags"] .btn-primary', 1200)
    page.click('input[name=title]')
    page.keyboard.type({'ru': 'Позвонить и уточнить срок', 'en': 'Call to confirm the deadline'}[LANG], delay=35)
    press(page, 'form[action*="/follow-ups"] .btn-primary', 1400)
    page.click('textarea[name=body]')
    page.keyboard.type(NOTE[LANG], delay=35)
    press(page, 'form[action*="/notes"] .btn-primary', 1800)
    scroll(page, 900, 80)
    page.wait_for_timeout(1200)
    visit(page, '/staff/leads', 2600)
    scroll(page, 350, 40)
    press(page, 'a[href*="status=offer"]', 1800)
    visit(page, '/staff/follow-ups?all=1', 2600)


def admin(page):
    visit(page, '/admin/', 2600)
    scroll(page, 900, 90)
    page.wait_for_timeout(1000)
    visit(page, '/admin/reports', 2200)
    scroll(page, 900, 90)
    page.wait_for_timeout(700)
    for path, wait in (('/admin/orders', 2400), (f'/admin/orders/{saved()["order"]}', 2800), ('/admin/messages', 2000), ('/admin/content/services', 2200), ('/review_transactions', 2400),
                       ('/manage_users', 2400), ('/admin/audit', 2400)):
        visit(page, path, wait)


def arabic(page):
    visit(page, '/', 2200)
    scroll(page, 900, 70)
    page.wait_for_timeout(800)


def phone(page):
    visit(page, '/', 1500)
    scroll(page, 1500, 90)
    page.wait_for_timeout(500)


def app_sign_in(page):
    page.goto('http://localhost:8081/')
    page.wait_for_timeout(1800)
    fields = page.locator('input')
    fields.nth(0).click()
    page.keyboard.type(CUSTOMER, delay=45)
    fields.nth(1).click()
    page.keyboard.type(PASSWORD, delay=45)
    page.get_by_text({'ru': 'Войти', 'en': 'Sign in'}[LANG], exact=True).click()
    page.wait_for_timeout(2600)


def tab(page, name):
    page.get_by_role('tab', name=name).click()
    page.wait_for_timeout(1800)


def android(page):
    app_sign_in(page)
    page.get_by_text(str(saved()['order'])).first.click()
    page.wait_for_timeout(2600)
    scroll(page, 500, 60)
    tab(page, {'ru': 'Новый заказ', 'en': 'New order'}[LANG])
    scroll(page, 400, 50)
    tab(page, {'ru': 'Цены', 'en': 'Prices'}[LANG])
    page.wait_for_timeout(1200)


SCENES = {  # name: (function, account, phone size)
    'site': (site, None, False), 'order': (order, CUSTOMER, False), 'twofa': (twofa, None, False),
    'staff': (staff, 'office-manager', False), 'accept': (accept, CUSTOMER, False), 'crm': (crm, 'office-manager', False),
    'admin': (admin, 'office-admin', False), 'arabic': (arabic, None, False), 'phone': (phone, None, True),
    'android': (android, None, True),
}


def record(browser, name):
    run, account, small = SCENES[name]
    if name == 'twofa':
        subprocess.run(['docker', 'exec', '-i', 'glagol-web-1', 'flask', 'reset-2fa'], input=b'office-manager\n', check=True,
                       capture_output=True)
    state = f'{STATE}/{account}.json' if account else None
    if account and not os.path.exists(state):
        context = browser.new_context()
        sign_in(context, account, LANG)
        context.storage_state(path=state)
        context.close()
    # the language is part of the session, so it is set before the camera starts
    context = browser.new_context(storage_state=state)
    page = context.new_page()
    language(page, 'ar' if name == 'arabic' else LANG)
    ready = context.storage_state()
    context.close()
    folder = f'{RAW}/{name}-{LANG}'
    shutil.rmtree(folder, ignore_errors=True)
    size = {'width': 390, 'height': 844} if small else {'width': W, 'height': H}
    context = browser.new_context(viewport=size, storage_state=ready, record_video_dir=folder, record_video_size=size,
                                  locale='ru-RU' if LANG == 'ru' else 'en-US', is_mobile=small, has_touch=small)
    context.add_init_script(HIDE_DATES)
    if not small:
        context.add_init_script(CURSOR)
    page = context.new_page()
    problems = []
    watch(page, problems)
    try:
        run(page)
    except Exception:
        page.screenshot(path=f'{STATE}/failed-{name}-{LANG}.png')
        raise
    finally:
        page.wait_for_timeout(300)
        context.close()
    if problems:
        sys.exit(f'{name}: {problems}')
    clip = next(f for f in os.listdir(folder) if f.endswith('.webm'))
    os.replace(f'{folder}/{clip}', f'{RAW}/{name}-{LANG}.webm')
    shutil.rmtree(folder)
    print(name, LANG, 'ok', flush=True)


if __name__ == '__main__':
    with sync_playwright() as p:
        chrome = p.chromium.launch(executable_path=CHROME, args=[f'--lang={LANG}'], env={**os.environ, 'LANGUAGE': LANG})
        for scene in sys.argv[2:] or SCENES:
            record(chrome, scene)
        chrome.close()
