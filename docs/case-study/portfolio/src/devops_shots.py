"""Screenshots of the running monitoring tools (during the load test)."""
import sys

from common import CHROME, ENV, HIDE_DATES, IMG
from playwright.sync_api import sync_playwright

PAGES = {
    'locust-charts': ('http://127.0.0.1:8089/?tab=charts', 4000),
    'locust-stats': ('http://127.0.0.1:8089/', 3000),
    'grafana': ('http://127.0.0.1:3006/d/glagol-overview?from=now-8m&to=now&kiosk&theme=dark', 6000),
    'prometheus-targets': ('http://127.0.0.1:9096/targets', 2500),
    'prometheus-alerts': ('http://127.0.0.1:9096/alerts', 2500),
    'alertmanager': ('http://127.0.0.1:9094/#/alerts', 2500),
    'glitchtip': ('http://127.0.0.1:8098/login', 3000),
}
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=CHROME)
    context = browser.new_context(viewport={'width': 1600, 'height': 900}, device_scale_factor=1.5, locale='en-US')
    context.add_init_script(HIDE_DATES)
    for name in sys.argv[1:]:
        url, wait = PAGES[name]
        page = context.new_page()
        if name == 'grafana':
            page.goto('http://127.0.0.1:3006/login')
            answer = page.request.post('http://127.0.0.1:3006/login', data={'user': 'admin', 'password': ENV['GRAFANA_ADMIN_PASSWORD']})
            assert answer.ok, answer.status
        page.goto(url)
        page.wait_for_timeout(wait)
        if name == 'glitchtip':
            page.fill('input[type=email], input[name=email]', ENV['GLITCHTIP_ADMIN_EMAIL'])
            page.fill('input[type=password]', ENV['GLITCHTIP_ADMIN_PASSWORD'])
            page.keyboard.press('Enter')
            page.wait_for_timeout(4000)
            page.goto('http://127.0.0.1:8098/glagol/issues')
            page.wait_for_timeout(4000)
        page.screenshot(path=f'{IMG}/{name}.png')
        print(name)
        page.close()
    browser.close()
