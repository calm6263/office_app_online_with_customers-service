"""Cover, diagrams and evidence pictures (RU / EN) from real screenshots. Usage: python images.py <out dir>"""
import html as H
import os
import subprocess
import sys
import tempfile

from facts import COVERAGE, MEDIAN, P95, REQUESTS, TABLES, TESTS, USERS

HERE = os.path.dirname(os.path.abspath(__file__))
IMG = f'{HERE}/../img'
OUT = (sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser('~/Desktop/portfoil/glagol')) + '/media'
os.makedirs(OUT, exist_ok=True)
DARK = '#0b1f17'
CSS = '*{box-sizing:border-box;margin:0}body{width:1600px;height:900px;font-family:"Noto Sans","DejaVu Sans",sans-serif;overflow:hidden}'
NAME = {'ru': 'Гла<em>гол</em>', 'en': 'Gla<em>gol</em>'}


def shot(html, png):
    with tempfile.NamedTemporaryFile('w', suffix='.html', dir=HERE, delete=False) as f:
        f.write(html)
    subprocess.run(['chromium-browser', '--headless=new', '--no-sandbox', '--disable-gpu', '--hide-scrollbars', '--allow-file-access-from-files',
                    '--force-device-scale-factor=1.5', '--window-size=1600,900', '--virtual-time-budget=3000',
                    f'--screenshot={png}', f'file://{f.name}'], capture_output=True, check=True)
    os.remove(f.name)


def page(css, body):
    return f'<!doctype html><html><head><meta charset="utf-8"><style>{CSS}{css}</style></head><body>{body}</body></html>'


# ---- cover ----------------------------------------------------------------------------------------------------
COVER = {
 'ru': ('TRANSLATION OFFICE · WEB + ANDROID · CRM', 'Бюро переводов онлайн: сайт, личный кабинет, CRM и панели офиса, REST API и Android-приложение на общих правилах заказа.',
        [(TESTS, 'автотестов'), (COVERAGE, 'покрытие'), (USERS, 'пользователей одновременно')]),
 'en': ('TRANSLATION OFFICE · WEB + ANDROID · CRM', 'Online translation office: website, customer account, CRM and office panels, REST API and Android app on one set of order rules.',
        [(TESTS, 'automated tests'), (COVERAGE, 'coverage'), (USERS, 'concurrent users')]),
}
CHIPS = ['Flask', 'CRM', 'PostgreSQL · RLS', 'Redis', 'REST API', 'Android', 'LLM · Ollama', 'Docker', 'Kubernetes', 'nginx', 'Grafana', 'YooKassa']


def cover(lang):
    tag, lead, nums = COVER[lang]
    chips = ''.join(f'<i>{c if lang == "en" else c.replace("YooKassa", "ЮKassa")}</i>' for c in CHIPS)
    met = ''.join(f'<div><b>{a}</b><span>{b}</span></div>' for a, b in nums)
    win = lambda f, style: f'<div class="w" style="{style}"><div class="bar"><s></s><s></s><s></s></div><img src="file://{IMG}/{f}-{lang}.png"></div>'
    shot(page(f"""
body{{background:radial-gradient(circle at 85% 20%,#14603f 0,{DARK} 55%);color:#fff;position:relative}}
.l{{position:absolute;left:90px;top:120px;width:640px}}
.tag{{display:inline-block;border:1px solid #2dd4bf66;color:#5eead4;border-radius:30px;padding:7px 18px;font-size:17px;letter-spacing:.1em}}
h1{{font-size:104px;font-weight:800;margin:26px 0 18px;letter-spacing:-2px}}h1 em{{font-style:normal;color:#2dd4bf}}
p{{font-size:25px;line-height:1.45;color:#e2e8f0}}
.c{{margin-top:30px;display:flex;flex-wrap:wrap;gap:10px}}.c i{{font-style:normal;background:#143326;border:1px solid #2a5a46;border-radius:9px;padding:7px 14px;font-size:17px;font-weight:700}}
.m{{display:flex;gap:46px;margin-top:40px}}.m b{{display:block;font-size:46px;font-weight:800}}.m span{{font-size:16px;color:#94a3b8}}
.w{{position:absolute;border-radius:14px;overflow:hidden;box-shadow:0 30px 70px #000a;border:1px solid #2a5a46;background:#fff}}
.w .bar{{height:26px;background:#143326;display:flex;gap:7px;padding:8px 12px}}.w .bar s{{width:10px;height:10px;border-radius:50%;background:#3f6f5b}}
.w img{{display:block;width:100%}}""",
              f'<div class="l"><span class="tag">{tag}</span><h1>{NAME[lang]}</h1><p>{lead}</p><div class="c">{chips}</div><div class="m">{met}</div></div>'
              + win('site', 'left:800px;top:90px;width:720px') + win('admin', 'left:930px;top:430px;width:620px')), f'{OUT}/00-cover-{lang}.png')


# ---- architecture ---------------------------------------------------------------------------------------------
ARCH = {
 'ru': dict(h='Архитектура «Глагола»', sub='Один backend и одни правила заказа для всех', site='Сайт', sites='услуги, заявка, личный кабинет',
            office='Панели офиса', offices='доска заказов, финансы, отчёты', crm='клиенты, обращения, история общения, напоминания', mob='Android', mobs='React Native · REST API',
            ngxs='лимиты, статика, заголовки защиты', app='Flask + gunicorn', apps='общие правила: заказ,<br>согласие, цена, оплата, файлы',
            pgs='RLS, блокировки строк, CHECK', rds='кэш с подписью, лимиты', wk='Фоновый обработчик', wks='письма, SMS, сверка платежей',
            llm='Ollama', llms='локальная LLM-модель (включается отдельно)', mon='Grafana · Prometheus · Alertmanager · GlitchTip', mons='метрики, алерты, ошибки',
            yk='ЮKassa API', yks='оплата + перепроверка платежа', ops='Проверки и эксплуатация',
            opss=f'{TESTS} тестов на SQLite и PostgreSQL · тесты RLS · bandit · pip-audit · Locust · шифрованные резервные копии', zone='Docker Compose · Kubernetes (kind)'),
 'en': dict(h='Glagol architecture', sub='One backend and one set of order rules for everyone', site='Website', sites='services, orders, customer account',
            office='Office panels', offices='order board, finance, reports', crm='customers, leads, contact history, reminders', mob='Android', mobs='React Native · REST API',
            ngxs='rate limits, static files, security headers', app='Flask + gunicorn', apps='shared rules: order,<br>consent, price, payment, files',
            pgs='RLS, row locks, CHECK', rds='signed cache, rate limits', wk='Background worker', wks='e-mails, SMS, payment checks',
            llm='Ollama', llms='local LLM (switched on separately)', mon='Grafana · Prometheus · Alertmanager · GlitchTip', mons='metrics, alerts, errors',
            yk='YooKassa API', yks='payment + re-check', ops='Checks and operations',
            opss=f'{TESTS} tests on SQLite and PostgreSQL · RLS tests · bandit · pip-audit · Locust · encrypted backups', zone='Docker Compose · Kubernetes (kind)'),
}


def arch(lang):
    t = ARCH[lang]
    box = lambda x, y, w, a, b, c='': f'<div class="b {c}" style="left:{x}px;top:{y}px;width:{w}px">{a}<span>{b}</span></div>'
    shot(page("""
body{background:#f6faf7;color:#0b1f17;position:relative}
h2{position:absolute;left:60px;top:36px;font-size:34px;font-weight:800}h2 small{display:block;font-size:18px;color:#5b7267;font-weight:500;margin-top:6px}
.b{position:absolute;border-radius:14px;background:#fff;border:2px solid #c4d6cc;padding:14px 18px;font-size:20px;font-weight:700;box-shadow:0 6px 18px #0b1f1710}
.b span{display:block;font-size:15px;font-weight:500;color:#5b7267;margin-top:5px;line-height:1.35}
.t{border-color:#0f766e;background:#f0fdfa}.d{border-color:#143326;background:#0b1f17;color:#fff}.d span{color:#9db8ab}.o{border-color:#d97706;background:#fffbeb}
.zone{position:absolute;border:2px dashed #8fab9d;border-radius:20px}.zl{position:absolute;font-size:15px;color:#5b7267;font-weight:700;letter-spacing:.05em;text-transform:uppercase}
svg{position:absolute;left:0;top:0}""", f"""<h2>{t['h']}<small>{t['sub']}</small></h2>
<div class="zone" style="left:560px;top:160px;width:1000px;height:550px"></div><div class="zl" style="left:580px;top:170px">{t['zone']}</div>
<svg width="1600" height="900"><defs><marker id="a" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto"><path d="M0,0 L10,5 L0,10z" fill="#4b6357"/></marker></defs>
<g stroke="#4b6357" stroke-width="2.5" fill="none" marker-end="url(#a)">
<path d="M330 220 L598 388"/><path d="M330 360 L598 420"/><path d="M330 500 L598 450"/><path d="M330 640 L598 482"/><path d="M840 435 L928 435"/>
<path d="M1240 400 L1328 300"/><path d="M1240 435 L1328 435"/><path d="M1000 480 L880 578"/><path d="M1180 480 L1260 578"/>
<path d="M760 668 L1040 748"/><path d="M1085 272 L1085 358" stroke-dasharray="6 6"/></g></svg>
{box(60, 170, 270, t['site'], t['sites'])}{box(60, 310, 270, t['office'], t['offices'])}{box(60, 450, 270, 'CRM', t['crm'], 't')}{box(60, 600, 270, t['mob'], t['mobs'])}
{box(600, 380, 240, 'nginx', t['ngxs'], 'd')}{box(930, 360, 310, t['app'], t['apps'], 't')}
{box(1330, 235, 215, 'PostgreSQL', t['pgs'])}{box(1330, 390, 215, 'Redis', t['rds'])}{box(890, 190, 410, t['mon'], t['mons'])}
{box(620, 580, 300, t['wk'], t['wks'])}{box(1150, 580, 340, t['llm'], t['llms'])}
{box(1042, 745, 320, t['yk'], t['yks'], 'o')}{box(60, 745, 880, t['ops'], t['opss'])}"""), f'{OUT}/04-architecture-{lang}.png')


# ---- evidence, tools, two-factor, phones, assistant -----------------------------------------------------------
NIGHT = f"""body{{background:{DARK};color:#fff;position:relative}}
h2{{position:absolute;left:56px;top:34px;font-size:34px;font-weight:800}}h2 small{{display:block;font-size:17px;color:#9db8ab;font-weight:500;margin-top:6px}}"""
PROOF = {
 'ru': ('Доказательства: нагрузка и эксплуатация', 'Реальные замеры на работающей системе · ноутбук, лимиты запросов на время теста выключены',
        [(USERS, 'пользователей одновременно'), ('0', 'ошибок'), (f'{MEDIAN} мс', 'медиана ответа'), (f'{P95} мс', '95% ответов быстрее'), (TESTS, 'автотестов'), (TABLES, 'таблиц под защитой RLS')],
        'Grafana во время нагрузочного теста', f'Locust: {REQUESTS["ru"]} запросов без ошибок', 'Kubernetes: поды приложения работают'),
 'en': ('Evidence: load and operations', 'Real measurements on the running system · laptop, rate limits switched off during the test',
        [(USERS, 'concurrent users'), ('0', 'errors'), (f'{MEDIAN} ms', 'median response'), (f'{P95} ms', '95% of responses under'), (TESTS, 'automated tests'), (TABLES, 'tables guarded by RLS')],
        'Grafana during the load test', f'Locust: {REQUESTS["en"]} requests, no errors', 'Kubernetes: application pods running'),
}


def proof(lang):
    h, sub, nums, g, l, e = PROOF[lang]
    n = ''.join(f'<div class="n"><b>{a}</b><span>{b}</span></div>' for a, b in nums)
    f = lambda x, y, w, hh, name, cap: (f'<div class="f" style="left:{x}px;top:{y}px;width:{w}px;height:{hh}px"><img src="file://{IMG}/{name}.png"></div>'
                                        f'<div class="c" style="left:{x + 2}px;top:{y + hh + 10}px">{cap}</div>')
    shot(page(NIGHT + """.nums{position:absolute;left:56px;top:170px;width:350px;display:grid;grid-template-columns:1fr 1fr;gap:38px 18px}
.n b{display:block;font-size:40px;font-weight:800;color:#2dd4bf;line-height:1.05;white-space:nowrap}.n span{font-size:15px;color:#cbd5e1;line-height:1.3;display:block;margin-top:4px}
.f{position:absolute;border-radius:12px;overflow:hidden;border:1px solid #2a5a46;box-shadow:0 18px 40px #0008;background:#fff}.f img{display:block;width:100%;height:100%;object-fit:cover;object-position:top left}
.c{position:absolute;font-size:16px;color:#cbd5e1;font-weight:600}""", f'<h2>{h}<small>{sub}</small></h2><div class="nums">{n}</div>'
              + f(450, 140, 1095, 400, 'grafana', g) + f(450, 590, 535, 240, 'locust-stats', l) + f(1010, 590, 535, 240, 'k8s-pods', e)), f'{OUT}/18-evidence-{lang}.png')


TOOLS = {
 'ru': ('Инструменты DevOps — всё запущено и работает', 'Скриншоты с работающего стенда',
        ['Kubernetes (kind) — приложение', 'Kubernetes — поды', 'Grafana — дашборд', 'Правила оповещений',
         'GlitchTip — ошибки приложения', 'Locust — нагрузочный тест', 'Docker Compose — сервисы', 'Проверки кода одной командой'],
        'Проверки: тесты на SQLite и PostgreSQL · тесты RLS · bandit · pip-audit · npm audit · Playwright'),
 'en': ('DevOps tools — all deployed and running', 'Screenshots from the running environment',
        ['Kubernetes (kind) — workloads', 'Kubernetes — pods', 'Grafana — dashboard', 'Alert rules',
         'GlitchTip — application errors', 'Locust — load test', 'Docker Compose — services', 'Code checks in one command'],
        'Checks: tests on SQLite and PostgreSQL · RLS tests · bandit · pip-audit · npm audit · Playwright'),
}


def tools(lang):
    h, sub, labels, ci = TOOLS[lang]
    sources = ['k8s-workloads.png', 'k8s-pods.png', 'grafana.png', 'prometheus-alerts.png', 'glitchtip.png', 'locust-charts.png', 'compose.txt', 'checks.txt']
    tiles = ''
    for i, (label, src) in enumerate(zip(labels, sources)):
        body = f'<img src="file://{IMG}/{src}">' if src.endswith('png') else f'<pre>{H.escape(open(f"{IMG}/{src}").read())}</pre>'
        tiles += f'<div class="t" style="left:{56 + i % 4 * 378}px;top:{140 + i // 4 * 340}px"><div class="s">{body}</div><div class="l">{label}</div></div>'
    shot(page(NIGHT + """.t{position:absolute;width:358px}
.s{height:262px;border-radius:12px;overflow:hidden;border:1px solid #2a5a46;background:#fff;box-shadow:0 14px 30px #0008}
.s img{width:100%;height:100%;object-fit:cover;object-position:top left}
.s pre{margin:0;height:100%;background:#04110b;color:#86efac;font:10.5px/1.4 "DejaVu Sans Mono",monospace;padding:12px 14px}
.l{margin-top:9px;font-size:15px;font-weight:700;color:#e2e8f0}.ci{position:absolute;left:56px;top:830px;font-size:16px;color:#5eead4;font-weight:600}""",
              f'<h2>{h}<small>{sub}</small></h2>{tiles}<div class="ci">{ci}</div>'), f'{OUT}/19-devops-tools-{lang}.png')


TWOFA = {
 'ru': ('Двухфакторный вход', 'Обязателен для администратора и сотрудников, по желанию — для клиентов',
        ['Подключение: QR-код или секрет', 'Резервные коды — показываются один раз', 'Проверка кода при входе'],
        ['Код принимается один раз', 'Резервные коды — только хеши', 'Блокировка после ошибок', 'Сброс администратором с записью в журнал']),
 'en': ('Two-factor login', 'Required for admins and staff, optional for customers',
        ['Set-up: QR code or secret', 'Recovery codes, shown once', 'The code check at sign-in'],
        ['A code works once', 'Recovery codes stored as hashes', 'Locked after wrong codes', 'Admin reset recorded in the audit log']),
}


def twofa(lang):
    h, sub, caps, chips = TWOFA[lang]
    cards = ''.join(f'<figure><img src="file://{IMG}/2fa-{i}-{lang}.png"><figcaption>{c}</figcaption></figure>' for i, c in enumerate(caps, 1))
    shot(page(f"""body{{background:radial-gradient(900px 500px at 100% 0,rgba(20,184,166,.28),transparent 60%),{DARK};color:#e2e8f0;padding:46px 56px}}
h1{{font-size:44px;color:#fff}} h1 b{{color:#2dd4bf}} p.s{{color:#9db8ab;font-size:20px;margin:8px 0 22px}}
.g{{display:grid;grid-template-columns:repeat(3,1fr);gap:22px}}figure{{background:#fff;border-radius:14px;overflow:hidden;box-shadow:0 18px 40px rgba(0,0,0,.45)}}
figure img{{width:100%;height:520px;object-fit:contain;background:#f7f5f2;display:block}}figcaption{{color:#0b1f17;font-size:18px;font-weight:600;padding:12px 16px}}
.c{{display:flex;gap:12px;margin-top:24px}} .c span{{border:1px solid rgba(45,212,191,.5);color:#99f6e4;border-radius:99px;padding:7px 16px;font-size:17px}}""",
              f'<h1><b>2FA</b> · {h}</h1><p class="s">{sub}</p><div class="g">{cards}</div><div class="c">{"".join(f"<span>{c}</span>" for c in chips)}</div>'),
         f'{OUT}/20-two-factor-{lang}.png')


PHONES = {'ru': ('Android-приложение', 'Те же заказы, цены и согласования, что и на сайте · экраны веб-сборки', ['Вход', 'Мои заказы', 'Заказ и цена', 'Новый заказ']),
          'en': ('Android app', 'The same orders, prices and approvals as on the website · screens of the web build', ['Sign in', 'My orders', 'Order and quote', 'New order'])}


def phones(lang):
    h, sub, caps = PHONES[lang]
    cards = ''.join(f'<figure><img src="file://{IMG}/app-{i}-{lang}.png"><figcaption>{c}</figcaption></figure>' for i, c in enumerate(caps, 1))
    shot(page(f"""body{{background:radial-gradient(900px 500px at 100% 0,rgba(20,184,166,.28),transparent 60%),{DARK};color:#e2e8f0;padding:34px 56px}}
h1{{font-size:40px;color:#fff}}p{{color:#9db8ab;font-size:19px;margin:4px 0 18px}}.g{{display:flex;justify-content:space-around}}
figure{{text-align:center}}figure img{{height:680px;border-radius:30px;border:8px solid #04110b;box-shadow:0 20px 50px #0009;display:block}}figcaption{{font-size:18px;font-weight:600;margin-top:10px}}""",
              f'<h1>{h}</h1><p>{sub}</p><div class="g">{cards}</div>'), f'{OUT}/17-android-{lang}.png')


LLM = {
 'ru': ('LLM-ассистент бюро: как он работает', 'Сначала услуги из каталога, потом слова модели',
        [('Вопрос', 'Посетитель пишет обычными словами: «нужно подать диплом в зарубежный университет».'),
         ('Вектор', 'Модель эмбеддингов переводит смысл вопроса в вектор. Вопросы не сохраняются.'),
         ('Поиск', 'Находятся до трёх подходящих услуг из каталога. Нет модели — поиск идёт по словам.'),
         ('Ответ LLM', 'Модель получает вопрос и описание найденных услуг и поясняет выбор в 2–3 предложениях.'),
         ('Проверка', 'Предложение с выдуманной ценой или ссылкой удаляется до показа.')],
        'Посетитель видит', 'карточки услуг с ценой и ссылкой из каталога + пояснение, которое появляется по предложениям',
        [('Данные остаются в бюро', 'Ollama с открытыми моделями на своём сервере, во внутренней сети.'),
         ('Модель не управляет заказами', 'Нет доступа к заказам, клиентам и файлам: она только пишет текст.'),
         ('Сбой не мешает заказу', 'Модель выключена или занята — посетитель видит услуги без пояснения.')]),
 'en': ('LLM assistant: how it works', 'Services from the catalogue first, the model’s words second',
        [('Question', 'A visitor writes in plain words: “I need to submit my diploma to a university abroad”.'),
         ('Vector', 'An embedding model turns the meaning of the question into a vector. Questions are not stored.'),
         ('Search', 'Up to three matching services are found in the catalogue. Without the model, the search goes by words.'),
         ('LLM answer', 'The model gets the question and the services found, and explains the choice in 2–3 sentences.'),
         ('Check', 'A sentence with an invented price or a link is removed before it is shown.')],
        'The visitor sees', 'service cards with a price and a link from the catalogue + an explanation, appearing sentence by sentence',
        [('Data stays in the office', 'Ollama with open models on your own server, on the internal network.'),
         ('The model does not run orders', 'No access to orders, customers or files: it only writes text.'),
         ('A failure does not block orders', 'Model off or busy: the visitor sees the services without the explanation.')]),
}


def assistant(lang, upto=99, png=None):
    """upto: how many of the 7 blocks are visible (frames of the video scene)."""
    title, sub, steps, see, seen, notes = LLM[lang]
    hide = lambda i: '' if i <= upto else ' style="visibility:hidden"'
    flow = ''.join(f'<div class="st"{hide(i)}><u>{i}</u><h3>{a}</h3><p>{b}</p></div>' for i, (a, b) in enumerate(steps, 1))
    low = ''.join(f'<div><h4>{a}</h4><p>{b}</p></div>' for a, b in notes)
    shot(page(f"""body{{background:{DARK};color:#e2e8f0;padding:48px 56px}}
h1{{font-size:42px;color:#fff}} .s{{color:#9db8ab;font-size:22px;margin:8px 0 32px}}.f{{display:grid;grid-template-columns:repeat(5,1fr);gap:34px}}
.st{{position:relative;background:#133025;border:1px solid #2a5a46;border-radius:14px;padding:22px 20px;height:400px}}
.st:not(:last-child)::after{{content:'→';position:absolute;right:-31px;top:170px;font-size:28px;color:#2dd4bf}}
.st u{{text-decoration:none;color:#2dd4bf;font-size:30px;font-weight:800}} h3{{font-size:28px;color:#fff;margin:4px 0 10px}}
.st p{{font-size:22px;line-height:1.42;color:#cbd5e1}}
.r{{margin:28px 0;background:#14603f;border-radius:14px;padding:20px 26px;font-size:21px;line-height:1.4}} .r b{{color:#5eead4}}
.n{{display:grid;grid-template-columns:repeat(3,1fr);gap:34px}} h4{{font-size:24px;color:#fff;margin-bottom:6px}} .n p{{font-size:21px;line-height:1.42;color:#a9c2b6}}""",
              f'<h1>{title}</h1><p class="s">{sub}</p><div class="f">{flow}</div><div class="r"{hide(6)}><b>{see}:</b> {seen}</div><div class="n"{hide(7)}>{low}</div>'),
         png or f'{OUT}/21-assistant-{lang}.png')


if __name__ == '__main__':
    plain = {'10-grafana': 'grafana', '11-k8s-workloads': 'k8s-workloads', '12-k8s-pods': 'k8s-pods',
             '13-locust': 'locust-charts', '14-glitchtip': 'glitchtip', '15-alertmanager': 'alertmanager'}
    named = {'01-site': 'site', '02-admin': 'admin', '03-crm': 'crm', '05-board': 'board', '10-leads': 'leads', '06-reports': 'reports', '07-order': 'order',
             '08-arabic': 'arabic', '09-finance': 'finance'}
    pairs = list(plain.items()) + [(f'{a}-{x}', f'{b}-{x}') for a, b in named.items() for x in ('ru', 'en')]
    for dst, src in pairs:
        if os.path.exists(f'{IMG}/{src}.png'):
            subprocess.run(['magick', f'{IMG}/{src}.png', '-strip', '-resize', '1600x>', '-quality', '88', f'{OUT}/{dst}.jpg'], check=True)
    for code in ('ru', 'en'):
        for draw in (cover, arch, proof, tools, twofa, phones, assistant):
            draw(code)
