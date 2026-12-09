"""Fill the project-card template (RU + EN). Usage: python card.py <out dir>"""
import copy, os, re, sys
import docx
from docx.shared import Cm, Pt, RGBColor
from content import EN, RU
from facts import strip_dates

TEMPLATE = os.environ.get('CARD_TEMPLATE', os.path.expanduser('~/Downloads/Telegram Desktop/portfoilo.docx'))
OUTDIR = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser('~/Desktop/portfoil/glagol')
MEDIA = f'{OUTDIR}/media'
HIDDEN = ('5. Клиент', '6. Год', '7. Срок')       # this card has no client and no dates

FONT = 'Times New Roman'


def set_runs(p, text, size=Pt(9), color=RGBColor(0, 0, 0), italic=None):
    """Write text into paragraph p; **lead** at the start is bold."""
    for r in list(p.runs):
        r._r.getparent().remove(r._r)
    m = re.match(r'\*\*(.+?)\*\*\s*(.*)', text, re.S)
    parts = [(m.group(1) + ' ', True), (m.group(2), False)] if m else [(text, False)]
    for t, b in parts:
        r = p.add_run(t); r.bold = b; r.italic = italic; r.font.size = size; r.font.name = FONT; r.font.color.rgb = color


def fill_cell(cell, items):
    ps = cell.paragraphs
    for extra in ps[1:]:
        extra._p.getparent().remove(extra._p)
    first = True
    for it in items:
        p = cell.paragraphs[0] if first else cell.add_paragraph()
        first = False
        if it.startswith('@'):
            for r in list(p.runs):
                r._r.getparent().remove(r._r)
            p.add_run().add_picture(f'{MEDIA}/{it[1:]}', width=Cm(9.4))
        else:
            set_runs(p, it)
        p.paragraph_format.space_after = Pt(3)


def set_label(cell, text):
    p = cell.paragraphs[0]
    for extra in cell.paragraphs[1:]:
        extra._p.getparent().remove(extra._p)
    for r in list(p.runs):
        r._r.getparent().remove(r._r)
    r = p.add_run(text); r.bold = True; r.font.size = Pt(9); r.font.name = FONT; r.font.color.rgb = RGBColor(0, 0, 0)


def renumber(d):
    """Three rows are gone, so the later numbers move up by three."""
    for tbl in d.tables:
        for row in tbl.rows:
            for run in row.cells[0].paragraphs[0].runs:
                m = re.match(r'(\d+)(.*)', run.text, re.S)
                if m and int(m[1]) > 7:
                    run.text = f'{int(m[1]) - 3}{m[2]}'


def build(L, lang):
    d = docx.Document(TEMPLATE)
    # header: title/subtitle; drop the «how to fill» instructions block
    paras = d.paragraphs
    set_runs(paras[0], L['title'], size=Pt(14)); paras[0].runs[0].bold = True
    set_runs(paras[1], L['subtitle'], size=Pt(12))
    drop = False
    for p in list(d.paragraphs):
        t = p.text.strip()
        if t.startswith('Как заполнять'):
            drop = True
        elif t.startswith('01.'):
            drop = False
        if drop:
            p._p.getparent().remove(p._p)
    # headings and hints
    for p in d.paragraphs:
        t = p.text.strip()
        if t in L['headings']:
            for r in p.runs[1:]:
                r._r.getparent().remove(r._r)
            p.runs[0].text = L['headings'][t]
        elif t in L['hints']:
            set_runs(p, L['hints'][t], size=Pt(9), italic=True)
        elif t.startswith('Ответственный'):
            set_runs(p, L['resp'], size=Pt(10))
        elif t.startswith('Дата передачи'):
            p._p.getparent().remove(p._p)
    # tables
    for tbl in d.tables:
        for row in list(tbl.rows):
            key = row.cells[0].text.strip()
            if key in HIDDEN:
                tbl._tbl.remove(row._tr)
            elif key in L['cells']:
                fill_cell(row.cells[1], L['cells'][key])
                if key in L['labels']:
                    set_label(row.cells[0], L['labels'][key])
    # «16. Что было сделано» — tool rows under it
    t16 = [t for t in d.tables if t.rows[0].cells[0].text.strip() in ('16. Что было сделано', '16. What was done')][0]
    proto = t16.rows[0]._tr
    for name, val in L['tools']:
        tr = copy.deepcopy(proto); t16._tbl.append(tr)
        row = t16.rows[-1]; set_label(row.cells[0], name); fill_cell(row.cells[1], [val])
    # 07. Key decisions: heading + hint + 2-column table cloned from the template, placed before the sign-off lines
    anchor = [p for p in d.paragraphs if p.text.strip().startswith(('Ответственный', 'Filled in by'))][0]._p
    h_src = [p for p in d.paragraphs if p.text.strip().startswith('06.')][0]
    hint_src = [p for p in d.paragraphs if p.text.strip() in (L['hints'].get('Что было предложено и к чему это привело.', 'Что было предложено и к чему это привело.'),)][0]
    h = copy.deepcopy(h_src._p); anchor.addprevious(h)
    hp = docx.text.paragraph.Paragraph(h, h_src._parent)
    for r in hp.runs[1:]:
        r._r.getparent().remove(r._r)
    hp.runs[0].text = L['decisions_h']
    hint = copy.deepcopy(hint_src._p); anchor.addprevious(hint)
    set_runs(docx.text.paragraph.Paragraph(hint, hint_src._parent), L['decisions_sub'], size=Pt(9), italic=True)
    tsrc = d.tables[1]
    newt = copy.deepcopy(tsrc._tbl); anchor.addprevious(newt)
    nt = docx.table.Table(newt, tsrc._parent)
    while len(nt.rows) > 1:
        newt.remove(nt.rows[-1]._tr)
    proto = copy.deepcopy(nt.rows[0]._tr)
    newt.remove(nt.rows[0]._tr)
    for name, why in L['decisions']:
        newt.append(copy.deepcopy(proto))
        row = nt.rows[-1]; set_label(row.cells[0], name); fill_cell(row.cells[1], [why])
    gap = copy.deepcopy(hint_src._p); anchor.addprevious(gap)
    set_runs(docx.text.paragraph.Paragraph(gap, hint_src._parent), '')
    for sec in d.sections:
        for p in sec.footer.paragraphs:
            if 'Шаблон' in p.text:
                set_runs(p, L['footer'], size=Pt(8), color=RGBColor(0x94, 0xA3, 0xB8))
    d.core_properties.author = ''; d.core_properties.last_modified_by = ''; d.core_properties.comments = ''
    d.core_properties.title = L['name'][0]
    name = 'portfoil.docx' if lang == 'ru' else 'portfoil-en.docx'
    renumber(d)
    d.save(f'{OUTDIR}/{name}')
    strip_dates(f'{OUTDIR}/{name}')
    return f'{OUTDIR}/{name}'


if __name__ == '__main__':
    for L, lang in ((RU, 'ru'), (EN, 'en')):
        print(build(L, lang))
