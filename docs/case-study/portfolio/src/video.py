"""Edit the recorded scenes into two cuts (RU / EN): captions burnt in, quiet synth music. Usage: python video.py <out dir> [ru en]"""
import os
import subprocess
import sys

OUT = sys.argv[1]
sys.argv = [sys.argv[0], OUT]
from facts import MEDIAN, P95, REQUESTS, TESTS, USERS  # noqa: E402
from images import IMG, assistant  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
RAW, TMP = f'{HERE}/../raw', f'{HERE}/../raw/tmp'
FONTS = '/usr/share/fonts/google-noto/NotoSans-'
BOLD, REGULAR = FONTS + 'Bold.ttf', FONTS + 'Regular.ttf'
W, H, FPS, BG = 1600, 900, 30, '0x0b1f17'
os.makedirs(TMP, exist_ok=True)
os.makedirs(f'{OUT}/video', exist_ok=True)

# (scene, speed, [captions (ru, en, when it starts as a part of the scene: (ru, en))])
SCENES = [
    ('site', 1.35, [('Глагол: бюро переводов онлайн', 'Glagol: an online translation office'),
                    ('Помощник подбирает услугу по описанию задачи', 'The assistant finds a service from a plain description', (.10, .10)),
                    ('Каталог услуг с ценами и страницей для каждой услуги', 'A service catalogue with prices and a page for every service', (.35, .35))]),
    ('order', 1.25, [('Заявка онлайн: услуга, языки, документы, согласие на обработку данных', 'Online order: service, languages, documents, personal-data consent'),
                     ('Клиент видит этапы своего заказа', 'The customer sees every stage of the order', (.64, .64))]),
    ('twofa', 1.2, [('Вход сотрудника с кодом из приложения (2FA)', 'Staff sign in with a code from an app (2FA)')]),
    ('staff', 1.15, [('Доска заказов для сотрудников', 'The order board for staff'),
                     ('Расчёт цены и отправка клиенту', 'A quote is prepared and sent to the customer', (.50, .50))]),
    ('accept', 1.0, [('Клиент принимает цену — работа начинается', 'The customer accepts the price and work starts')]),
    ('crm', 1.15, [('CRM: список клиентов с поиском и фильтрами', 'CRM: a customer list with search and filters'),
                   ('Карточка клиента: заказы, оплаты, долг, сообщения, заметки', 'Customer card: orders, payments, debt, messages, notes', (.25, .21)),
                   ('Обращения до первого заказа и напоминания сотрудникам', 'Leads before the first order, and reminders for staff', (.74, .79))]),
    ('admin', 1.25, [('Панель администратора: выручка, заказы, долги', 'Admin dashboard: revenue, orders, debts'),
                     ('Отчёты по месяцам и услугам', 'Reports by month and by service', (.30, .30)),
                     ('Заказы и их история, сообщения клиентам, услуги и цены', 'Orders and their history, customer messages, services and prices', (.60, .65)),
                     ('Операции, сотрудники, журнал действий', 'Transactions, staff, audit log', (.80, .85))]),
    ('arabic', 1.2, [('Три языка интерфейса, включая арабский справа налево', 'Three interface languages, including right-to-left Arabic')]),
    ('phone', 1.2, [('Сайт на телефоне', 'The website on a phone')]),
    ('android', 1.1, [('Android-приложение: те же заказы и цены', 'Android app: the same orders and prices')]),
]
STILLS = [
    ('grafana', 4.5, f'Grafana во время нагрузки: {USERS} пользователей', f'Grafana under load: {USERS} users'),
    ('locust-stats', 5, f'Locust: {REQUESTS["ru"]} запросов без ошибок, медиана {MEDIAN} мс, 95% быстрее {P95} мс',
     f'Locust: {REQUESTS["en"]} requests, no errors, {MEDIAN} ms median, 95% under {P95} ms'),
    ('k8s-workloads', 4.5, 'Kubernetes: сайт, обработчик и резервные копии', 'Kubernetes: website, worker and backups'),
    ('k8s-pods', 4, 'Поды приложения работают', 'Application pods running'),
    ('glitchtip', 4, 'GlitchTip: отслеживание ошибок', 'GlitchTip: error tracking'),
]
TITLE = {'ru': ('Глагол', 'Бюро переводов онлайн: сайт, CRM и Android-приложение'),
         'en': ('Glagol', 'Online translation office: website, CRM and Android app')}
END = {'ru': ['Flask · PostgreSQL · Redis · REST API · Android · Ollama · Docker · Kubernetes · Grafana',
              f'{TESTS} автотестов · CRM · 2FA · изоляция данных в базе · {USERS} пользователей одновременно',
              'ИИ помогал в анализе и поиске ошибок и написал часть кода; результат проверен вручную.', 'Все решения по проекту приняты мной.'],
       'en': ['Flask · PostgreSQL · Redis · REST API · Android · Ollama · Docker · Kubernetes · Grafana',
              f'{TESTS} automated tests · CRM · 2FA · database-level isolation · {USERS} concurrent users',
              'AI helped with analysis and finding errors and wrote some of the code; the results were checked manually.', 'All project decisions are mine.']}
CODEC = ['-an', '-c:v', 'libx264', '-crf', '20', '-pix_fmt', 'yuv420p', '-r', str(FPS)]
FIT = f'scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color={BG},setsar=1,fps={FPS}'
SECONDS = [4.5, 4, 4, 4.5, 4, 4.5, 8]          # the last frame of the diagram stays long enough to read the notes


def run(args):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', *args], check=True)


def length(path):
    return float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path]))


def first_picture(path):
    """The browser window is empty until the first page appears: find the moment it shows something."""
    raw = subprocess.check_output(['ffmpeg', '-v', 'error', '-t', '6', '-i', path, '-vf', 'fps=10,scale=32:18,format=gray', '-f', 'rawvideo', '-'])
    frames = [raw[i:i + 576] for i in range(0, len(raw), 576)]
    return next((i / 10 + 0.4 for i, frame in enumerate(frames) if max(frame) - min(frame) > 60), 0.8)


def text(value, key):
    path = f'{TMP}/{key}.txt'
    with open(path, 'w') as f:
        f.write(value)
    return path


def captions(values, total, key, starts=(0,)):
    out = []
    for i, value in enumerate(values):
        a, b = starts[i] * total + 0.4, [*starts, 1][i + 1] * total - 0.1
        fade = f'if(lt(t,{a}+0.3),(t-{a})/0.3,if(gt(t,{b}-0.3),({b}-t)/0.3,1))'
        out.append(f"drawtext=expansion=none:fontfile={BOLD}:textfile={text(value, f'{key}{i}')}:fontsize=30:fontcolor=white:box=1:boxcolor={BG}@0.86:"
                   f"boxborderw=18:x=(w-text_w)/2:y=h-text_h-50:enable='between(t,{a},{b})':alpha='{fade}'")
    return out


def card(lines, seconds, path):
    """lines: (text, font, size, colour, y)"""
    draw = [f"drawtext=expansion=none:fontfile={font}:textfile={text(value, os.path.basename(path) + str(i))}:fontsize={size}:fontcolor={colour}:x=(w-text_w)/2:y={y}"
            for i, (value, font, size, colour, y) in enumerate(lines)]
    run(['-f', 'lavfi', '-i', f'color=c={BG}:s={W}x{H}:r={FPS}:d={seconds}', '-vf', ','.join(draw + ['fade=in:0:15', f'fade=out:st={seconds - 0.5}:d=0.5']), *CODEC, path])
    return path


def diagram(lang):
    frames, path = f'{TMP}/llm-{lang}.txt', f'{TMP}/llm-{lang}.mp4'
    with open(frames, 'w') as f:
        for i, seconds in enumerate(SECONDS, 1):
            png = f'{TMP}/llm{i}-{lang}.png'
            assistant(lang, i, png)
            f.write(f"file '{png}'\nduration {seconds}\n")
        f.write(f"file '{png}'\n")
    run(['-f', 'concat', '-safe', '0', '-i', frames, '-vf', f'{FIT},fade=in:0:9,fade=out:st={sum(SECONDS) - 0.3}:d=0.3', '-t', str(sum(SECONDS)), *CODEC, path])
    return path


def build(lang):
    pick = 0 if lang == 'ru' else 1
    name, subtitle = TITLE[lang]
    parts = [card([(name, BOLD, 96, '0x2dd4bf', 'h/2-110'), (subtitle, REGULAR, 34, 'white', 'h/2+20')], 4.5, f'{TMP}/title-{lang}.mp4')]
    for scene, speed, caps in SCENES:
        src, path = f'{RAW}/{scene}-{lang}.webm', f'{TMP}/{scene}-{lang}.mp4'
        if os.environ.get('ONLY') and scene not in os.environ['ONLY'].split(',') and os.path.exists(path):
            parts.append(path)                  # already cut
            continue
        start = first_picture(src)
        total = (length(src) - start) / speed
        run(['-i', src, '-vf', ','.join([f'trim={start},setpts=(PTS-STARTPTS)/{speed}', FIT, *captions([c[pick] for c in caps], total, f'{scene}{lang}', [c[2][pick] if len(c) > 2 else 0 for c in caps]),
                                         'fade=in:0:9', f'fade=out:st={total - 0.3:.2f}:d=0.3']), *CODEC, path])
        parts.append(path)
    parts.append(diagram(lang))
    for name_, seconds, ru, en in STILLS:
        path = f'{TMP}/{name_}-{lang}.mp4'
        run(['-loop', '1', '-t', str(seconds), '-i', f'{IMG}/{name_}.png', '-vf',
             ','.join([FIT, *captions([(ru, en)[pick]], seconds, name_ + lang), 'fade=in:0:9', f'fade=out:st={seconds - 0.3}:d=0.3']), *CODEC, path])
        parts.append(path)
    ys, sizes = [252, 330, 520, 570], [25, 30, 26, 26]
    parts.append(card([(name, BOLD, 64, '0x2dd4bf', 140)] + [(line, BOLD if i < 2 else REGULAR, sizes[i], 'white' if i < 2 else '0xcbd5e1', ys[i])
                                                           for i, line in enumerate(END[lang])], 9, f'{TMP}/end-{lang}.mp4'))
    listing, silent = f'{TMP}/list-{lang}.txt', f'{TMP}/silent-{lang}.mp4'
    with open(listing, 'w') as f:
        f.writelines(f"file '{p}'\n" for p in parts)
    run(['-f', 'concat', '-safe', '0', '-i', listing, '-c', 'copy', silent])
    total = length(silent)
    final = f'{OUT}/video/glagol-demo-{lang}.mp4'
    run(['-i', silent, '-i', music(total), '-map', '0:v', '-map', '1:a', '-c', 'copy', '-shortest', '-map_metadata', '-1', '-movflags', '+faststart', final])
    print(final, f'{total:.0f}s', flush=True)


def music(seconds):
    """Original ambient pad synthesised here (no third-party licence): slow, soft chords."""
    path = f'{TMP}/music.m4a'
    chords, bar = [(261.63, 329.63, 392.00), (220.00, 261.63, 329.63), (174.61, 220.00, 261.63), (196.00, 246.94, 293.66)], 8
    voices = [f"between(mod(t,{bar * 4}),{i * bar},{(i + 1) * bar})*({'+'.join(f'sin(2*PI*{f}*t)+0.3*sin(2*PI*{2 * f}*t)' for f in chord)})"
              for i, chord in enumerate(chords)]
    total = int(seconds) + 2
    run(['-f', 'lavfi', '-i', f"aevalsrc='0.05*({'+'.join(voices)})*(0.75+0.25*sin(2*PI*0.25*t))':s=44100:d={total}", '-af',
         f'lowpass=f=1400,aecho=0.8:0.7:400|900:0.25|0.15,volume=0.5,afade=t=in:d=3,afade=t=out:st={total - 5}:d=5', '-c:a', 'aac', '-b:a', '160k', path])
    return path


if __name__ == '__main__':
    for code in ('ru', 'en'):
        build(code)
