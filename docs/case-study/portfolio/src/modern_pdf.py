"""Designed portfolio PDF (RU + EN) from the same texts as the project card. Usage: python modern_pdf.py <out dir>"""
import html
import os
import re
import sys

from playwright.sync_api import sync_playwright

from content import EN, RU, VIDEO
from facts import COVERAGE, TESTS, USERS, strip_pdf

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser('~/Desktop/portfoil/glagol')
MEDIA = os.path.join(OUT, 'media')

T = {
    'ru': dict(kicker='Кейс · Full-stack + DevOps', task='Задача', solution='Решение', result='Результат',
               about='О проекте', role='Роль', category='Категория',
               metrics=[(TESTS, 'автотестов'), (COVERAGE, 'покрытие кода'), (USERS, 'пользователей одновременно'),
                        ('3', 'языка интерфейса'), ('2FA', 'для персонала и клиентов')],
               gallery=['Панель администратора', 'CRM', 'Android-приложение', 'Архитектура', 'Двухфакторный вход'], office='Сайт, заказы и отчёты', cases='Ключевые задачи', stack='Технологии', done='Что сделано',
               video='Видео-демо', video_txt='Запись работающей системы, без голоса, с субтитрами.',
               contact='Исходный код и подробный разбор решений — по запросу.',
               llm='LLM-ассистент', devops='DevOps на работающем стенде',
               quad=[('10-grafana.jpg', 'Grafana во время нагрузочного теста'), ('11-k8s-workloads.jpg', 'Kubernetes (kind): сайт, обработчик, CronJob'),
                     ('13-locust.jpg', f'Locust: {USERS} одновременных пользователей'), ('14-glitchtip.jpg', 'GlitchTip: отслеживание ошибок')]),
    'en': dict(kicker='Case study · Full-stack + DevOps', task='Challenge', solution='Solution', result='Outcome',
               about='About', role='Role', category='Category',
               metrics=[(TESTS, 'automated tests'), (COVERAGE, 'code coverage'), (USERS, 'concurrent users'),
                        ('3', 'interface languages'), ('2FA', 'for staff and customers')],
               gallery=['Admin dashboard', 'CRM', 'Android app', 'Architecture', 'Two-factor login'], office='Website, orders and reports', cases='Key challenges', stack='Technology', done='What was done',
               video='Video demo', video_txt='A recording of the running system, no voice, with captions.',
               contact='Source code and the detailed decisions write-up are available on request.',
               llm='LLM assistant', devops='DevOps on the running environment',
               quad=[('10-grafana.jpg', 'Grafana during the load test'), ('11-k8s-workloads.jpg', 'Kubernetes (kind): website, worker, CronJob'),
                     ('13-locust.jpg', f'Locust: {USERS} concurrent users'), ('14-glitchtip.jpg', 'GlitchTip: error tracking')]),
}


def md(text):
    """Escape, then **bold** → <strong>."""
    t = html.escape(text)
    return re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', t)


def paras(items, cls=''):
    return ''.join(f'<p class="{cls}">{md(x)}</p>' for x in items if not x.startswith('@'))


def img(name, caption=''):
    path = os.path.join(MEDIA, name)
    if not os.path.exists(path):
        return ''
    cap = f'<figcaption>{md(caption)}</figcaption>' if caption else ''
    return f'<figure class="shot"><img src="file://{path}" alt="">{cap}</figure>'


def media_pairs(items):
    """['@file', 'file — caption', ...] → [(file, caption)]"""
    out, cur = [], None
    for x in items:
        if x.startswith('@'):
            cur = x[1:]
            out.append([cur, ''])
        elif cur and x.startswith(cur):
            out[-1][1] = x.split('—', 1)[-1].strip()
            cur = None
    return out


def case_block(c, n, t):
    title = c[f'17.{n} Название задачи'][0]
    body = c[f'18.{n} Описание задачи']
    rows = ''
    for line, label, cls in zip(body, (t['task'], t['solution'], t['result']), ('p', 's', 'r')):
        text = re.sub(r'^\*\*[^*]+\*\*\s*', '', line)
        rows += f'<div class="step {cls}"><span>{label}</span><p>{md(text)}</p></div>'
    return f'<article class="case"><div class="num">0{n}</div><h3>{md(title)}</h3>{rows}</article>'


def build(L, lang):
    t, c = T[lang], L['cells']
    subtitle = c['2. Название проекта'][0].split(' — ', 1)[1]
    src = lambda f: f'file://{os.path.join(MEDIA, f)}'
    metrics = ''.join(f'<div class="metric"><b>{v}</b><span>{md(k)}</span></div>' for v, k in t['metrics'])
    solution = ''.join(f'<li>{md(x)}</li>' for x in c['12. Описание решения задачи'])
    results = ''.join(f'<li>{md(x.lstrip("— "))}</li>' for x in c['14. Описание результата'])
    extra = {f: cap for f, cap in media_pairs(c['Дополнительные медиа'])}
    ex = lambda prefix: next(((f, cap) for f, cap in extra.items() if f.startswith(prefix)), ('', ''))
    tools = ''.join(f'<div class="tool"><h4>{md(k)}</h4><p>{"".join(f"<i>{md(x.strip())}</i>" for x in v.split("·"))}</p></div>'
                    for k, v in L['tools'])
    decisions = ''.join(f'<div class="dec"><h4>{md(a)}</h4><p>{md(b)}</p></div>' for a, b in L['decisions'])
    cases = ''.join(case_block(c, n, t) for n in (1, 2, 3))
    media = [p for i in range(1, 5) for p in media_pairs(c[f'Медиа {i}'])]
    shots = [media[1], media[2], ex('17-'), media[3], ex('20-')]
    office = [media[0], ex('07-'), ex('05-'), ex('06-')]
    n = [0]

    def page(cls, body, title=''):
        n[0] += 1
        head = f'<header><h2>{title}</h2><span class="pg">{L["name"][0]} · {n[0]:02d}</span></header>' if title else ''
        return f'<section class="page {cls}">{head}{body}</section>'

    def four(items, title):
        return page('quad', '<div class="q">' + ''.join(f'<figure><img src="{src(f)}" alt=""><figcaption>{md(cap)}</figcaption></figure>'
                                                        for f, cap in items) + '</div>', title)

    pages = [
        page('cover', f"""
  <div class="cl">
    <span class="kicker">{t['kicker']}</span>
    <h1>{L['name'][1]}</h1>
    <p class="sub">{md(subtitle)}</p>
    <div class="metrics">{metrics}</div>
    <div class="facts">
      <div><span>{t['category']}</span>{md(c['1. Категория'][0])}</div>
    </div>
    <div class="watch">{''.join(f'<a href="{u}">▶ {n}</a>' for n, u in VIDEO[lang])}</div>
  </div>
  <div class="cr"><img src="{src(f'00-cover-{lang}.png')}" alt=""></div>"""),
        page('about', f"""
  <p class="lead">{md(c['4. Краткое описание'][0])} {md(c['4. Краткое описание'][1]) if len(c['4. Краткое описание']) > 1 else ''}</p>
  <div class="cols3">
    <div class="card"><h3>{t['task']}</h3><p><strong>{md(c['9. Название задачи'][0])}</strong></p>{paras(c['10. Описание задачи'])}</div>
    <div class="card"><h3>{t['role']}</h3>{paras(c['8. Роль'])}</div>
  </div>""", t['about']),
        page('sol', f"""
  <div class="cols2">
    <div><h3 class="acc">{md(c['11. Название решения задачи'][0])}</h3><ul class="check">{solution}</ul></div>
    <div class="card hi"><h3>{t['result']} — {md(c['13. Название результата'][0])}</h3><ul class="check res">{results}</ul></div>
  </div>""", t['solution']),
        page('cases', f'<div class="cols3c">{cases}</div>', t['cases']),
        four(office, t['office']),
        *[page('one', f'<div class="row"><figure class="big"><img src="{src(f)}" alt=""><figcaption>{md(cap)}</figcaption></figure></div>', title)
          for (f, cap), title in zip(shots, t['gallery'], strict=True)],
        page('one', f'<div class="row"><figure class="big"><img src="{src(f"21-assistant-{lang}.png")}" alt=""></figure></div>', t['llm']),
        four(t['quad'], t['devops']),
        page('stack', f'<div class="cols2s"><div class="tools">{tools}</div><div class="decs">{decisions}</div></div>', t['stack']),
        page('end', f"""<div class="closing big2"><div><h3>{t['done']}</h3><p>{md(c['16. Что было сделано'][0])}</p></div>
  <div><h3>{t['video']}</h3><p>{t['video_txt']}</p>{''.join(f'<a class="vlink" href="{u}">▶ {n}<small>{html.escape(u)}</small></a>' for n, u in VIDEO[lang])}<p>{t['contact']}</p></div></div>""", t['done']),
    ]

    css = """
@page { size: A4 landscape; margin: 0; }
:root { --bg:#0b1f17; --bg2:#103023; --card:#133025; --line:#24503f; --ink:#e2e8f0; --mute:#94a3b8;
        --teal:#2dd4bf; --teal2:#14b8a6; --gold:#fbbf24; --violet:#818cf8; --rose:#fb7185; }
* { box-sizing:border-box; }
html, body { margin:0; background:var(--bg); color:var(--ink); font-family:'Noto Sans',sans-serif; font-size:9.6pt; line-height:1.5;
             -webkit-print-color-adjust:exact; print-color-adjust:exact; }
.page { width:297mm; height:210mm; padding:13mm 15mm 12mm; position:relative; overflow:hidden; page-break-after:always;
        background: radial-gradient(160mm 110mm at 105% -10%, rgba(45,212,191,.14), transparent 60%),
                    radial-gradient(150mm 110mm at -10% 110%, rgba(129,140,248,.12), transparent 60%), var(--bg); }
.page:last-child { page-break-after:auto; }
header { display:flex; justify-content:space-between; align-items:baseline; margin-bottom:7mm; }
h2 { margin:0; font-size:20pt; letter-spacing:-.01em; color:#fff; display:flex; align-items:center; gap:3mm; }
h2::before { content:''; width:10mm; height:2.4mm; border-radius:2mm; background:linear-gradient(90deg,var(--teal),var(--violet)); }
.pg { font-size:8pt; color:var(--mute); letter-spacing:.1em; }
strong { color:#fff; }
.card { background:var(--card); border:1px solid var(--line); border-radius:4mm; padding:5mm 6mm; }
.card h3, h3.acc { margin:0 0 3mm; font-size:10pt; color:var(--teal); text-transform:uppercase; letter-spacing:.08em; }
.card p { margin:0 0 2.2mm; color:#cbd5e1; }
/* cover */
.cover { display:grid; grid-template-columns: 1fr 1.18fr; gap:10mm; align-items:center; padding:16mm 15mm; }
.kicker { display:inline-block; font-size:8pt; letter-spacing:.16em; text-transform:uppercase; color:var(--teal);
          border:1px solid rgba(45,212,191,.45); border-radius:99px; padding:1.2mm 4mm; }
.cover h1 { font-size:50pt; line-height:1; margin:7mm 0 3mm; color:#fff; letter-spacing:-.02em; }
.cover h1 em { font-style:normal; color:var(--teal); }
.cover .sub { font-size:13pt; color:#cbd5e1; margin:0 0 8mm; }
.metrics { display:grid; grid-template-columns:repeat(5,1fr); gap:2.5mm; }
.metric { background:rgba(255,255,255,.05); border:1px solid var(--line); border-radius:3mm; padding:3.5mm 2.5mm; }
.metric b { display:block; font-size:17pt; color:#fff; line-height:1.1; }
.metric span { font-size:7.2pt; color:var(--mute); line-height:1.3; display:block; margin-top:1mm; }
.facts { display:grid; grid-template-columns:1fr; gap:4mm; margin-top:8mm; font-size:8.5pt; color:#cbd5e1; }
.facts span { display:block; color:var(--teal); font-size:7pt; text-transform:uppercase; letter-spacing:.12em; margin-bottom:1mm; }
.cr img { width:100%; border-radius:4mm; box-shadow:0 20px 60px rgba(0,0,0,.55); border:1px solid var(--line); display:block; }
/* about */
.about .card p { font-size:11.8pt; line-height:1.6; } .about .card h3 { font-size:11.5pt; } .about .card { padding:7mm 8mm; }
.sol ul.check li { font-size:11.3pt; margin-bottom:4mm; line-height:1.5; } .sol h3 { font-size:11.5pt !important; } .sol .card { padding:7mm 8mm; }
.cases .step p { font-size:11.2pt; line-height:1.55; } .cases .case h3 { font-size:13pt; } .cases .step span { font-size:8.2pt; } .cases .case { padding:7mm 6mm; } .cases .step { margin-bottom:4.5mm; }
.lead { font-size:13.5pt; line-height:1.55; color:#e2e8f0; margin:0 0 8mm; max-width:250mm; }
.cols3 { display:grid; grid-template-columns:1fr 1fr; gap:6mm; }
/* solution */
.cols2 { display:grid; grid-template-columns:1.25fr 1fr; gap:9mm; }
.hi { background:linear-gradient(160deg,#1a4a38,#133025); }
ul.check { list-style:none; padding:0; margin:0; }
ul.check li { position:relative; padding-left:7mm; margin:0 0 3mm; color:#cbd5e1; }
ul.check li::before { content:''; position:absolute; left:0; top:1.5mm; width:3.4mm; height:3.4mm; border-radius:1mm;
                      background:linear-gradient(135deg,var(--teal2),var(--teal)); }
ul.res li::before { background:linear-gradient(135deg,var(--gold),#fb923c); }
/* cases */
.cols3c { display:grid; grid-template-columns:repeat(3,1fr); gap:5mm; }
.case { background:var(--card); border:1px solid var(--line); border-radius:4mm; padding:5mm; }
.case .num { font-size:24pt; font-weight:700; color:var(--teal); line-height:1; margin-bottom:2mm; }
.case h3 { margin:0 0 4mm; font-size:11.5pt; color:#fff; min-height:12mm; }
.step { margin-bottom:3mm; }
.step span { display:block; font-size:7.2pt; text-transform:uppercase; letter-spacing:.1em; font-weight:700; margin-bottom:.8mm; }
.step p { margin:0; color:#cbd5e1; font-size:8.8pt; }
.step.p span { color:var(--rose); } .step.s span { color:var(--violet); } .step.r span { color:var(--teal); }
/* images */
.shot { margin:0; background:var(--card); border:1px solid var(--line); border-radius:3.5mm; overflow:hidden; }
.shot img { width:100%; display:block; }
.shot figcaption { font-size:8pt; color:var(--mute); padding:2.2mm 3.5mm 2.8mm; }
.grid2 { display:grid; grid-template-columns:1fr 1fr; gap:5mm 7mm; width:205mm; margin:0 auto; }
.grid2 .shot img { height:66mm; object-fit:cover; object-position:top center; }
.cols2i { display:grid; grid-template-columns:1fr 1fr; gap:7mm; align-items:start; }
.cols2w { display:grid; grid-template-columns:1.45fr 1fr; gap:7mm; align-items:start; }
.closing { display:grid; gap:5mm; }
.closing > div { background:var(--card); border:1px solid var(--line); border-radius:4mm; padding:5mm 6mm; }
.closing h3 { margin:0 0 2mm; color:var(--teal); font-size:10pt; text-transform:uppercase; letter-spacing:.08em; }
.closing p { margin:0 0 2mm; color:#cbd5e1; }
/* one image per page: whole image, never cropped */
.one figure.big { margin:0 auto; display:flex; flex-direction:column; align-items:center; }
.one figure.big img { max-width:267mm; max-height:158mm; width:auto; height:auto; display:block; border-radius:3mm;
                      border:1px solid var(--line); box-shadow:0 14px 40px rgba(0,0,0,.5); }
.one figure.big figcaption { font-size:10pt; color:#cbd5e1; margin-top:4mm; text-align:center; max-width:250mm; }
.end .closing.big2 { grid-template-columns:1fr 1fr; gap:8mm; margin-top:10mm; }
.end .closing.big2 p { font-size:12pt; line-height:1.6; }

.one .row { height:160mm; display:flex; align-items:center; justify-content:center; }
.q { display:grid; grid-template-columns:1fr 1fr; gap:4mm 8mm; justify-items:center; }
.q figure { margin:0; text-align:center; }
.q img { max-height:71mm; max-width:128mm; width:auto; height:auto; display:block; margin:0 auto; border-radius:2.5mm;
         border:1px solid var(--line); box-shadow:0 10px 30px rgba(0,0,0,.5); }
.q figcaption { font-size:9pt; color:#cbd5e1; margin-top:2mm; }
.vlink { display:block; text-decoration:none; color:#fff; background:rgba(45,212,191,.12); border:1px solid rgba(45,212,191,.45);
         border-radius:3mm; padding:3mm 4mm; margin:0 0 3mm; font-weight:700; font-size:12pt; }
.vlink small { display:block; font-weight:400; font-size:8.5pt; color:var(--teal); word-break:break-all; margin-top:1mm; }
.watch { display:flex; gap:3mm; margin-top:7mm; }
.watch a { text-decoration:none; color:#0b1f17; background:var(--teal); border-radius:99px; padding:2mm 5mm; font-weight:700; font-size:10pt; }
/* stack */
.cols2s { display:grid; grid-template-columns:1fr 1.15fr; gap:8mm; }
.tools { display:grid; gap:1.5mm; align-content:start; }
.tool h4 { margin:0 0 .5mm; font-size:7.2pt; line-height:1.3; color:var(--teal); text-transform:uppercase; letter-spacing:.1em; }
.tool p { margin:0; display:flex; flex-wrap:wrap; gap:1.2mm; }
.tool i { font-style:normal; font-size:7.2pt; line-height:1.35; background:var(--card); border:1px solid var(--line); border-radius:99px; padding:.3mm 2mm; color:#cbd5e1; }
.decs { display:grid; grid-template-columns:1fr 1fr; gap:3mm; align-content:start; }
.dec { background:var(--card); border-left:1mm solid var(--teal); border-radius:0 3mm 3mm 0; padding:2.6mm 3.6mm; }
.dec h4 { margin:0 0 .8mm; font-size:8.8pt; color:#fff; } .dec p { margin:0; font-size:7.8pt; line-height:1.38; color:var(--mute); }
"""
    doc = (f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><title>{L["name"][0]} — {t["kicker"]}</title>'
           f'<style>{css}</style></head><body>{"".join(pages)}</body></html>')
    path = os.path.join(OUT, f'.portfolio-{lang}.html')
    with open(path, 'w') as f:
        f.write(doc)
    return path


if __name__ == '__main__':
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path='/usr/bin/chromium-browser')
        for L, lang, name in ((RU, 'ru', 'portfoil-modern.pdf'), (EN, 'en', 'portfoil-modern-en.pdf')):
            src = build(L, lang)
            page = b.new_page()
            page.goto(f'file://{src}'); page.wait_for_load_state('networkidle')
            page.pdf(path=os.path.join(OUT, name), format='A4', landscape=True, print_background=True, prefer_css_page_size=True,
                     margin={'top': '0', 'right': '0', 'bottom': '0', 'left': '0'})
            page.close()
            os.remove(src)
            strip_pdf(os.path.join(OUT, name))
            print(os.path.join(OUT, name))
        b.close()
