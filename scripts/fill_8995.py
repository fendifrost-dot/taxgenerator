"""Fill Form 8995 for 2023, 2024, or 2025 from official IRS templates."""
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, ArrayObject
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase.pdfmetrics import stringWidth

REPO = Path(__file__).parent.parent
FORMS = REPO / 'public' / 'irs-forms'


def _widgets(year):
    reader = PdfReader(str(FORMS / f'f8995_{year}.pdf'))
    out = {}
    page = reader.pages[0]
    annots = page.get('/Annots') or []
    if hasattr(annots, 'get_object'):
        annots = annots.get_object()
    for annot_ref in annots:
        annot = annot_ref.get_object() if hasattr(annot_ref, 'get_object') else annot_ref
        if annot.get('/Subtype') != '/Widget' or not annot.get('/Rect'):
            continue
        title = annot.get('/T')
        parent = annot.get('/Parent')
        parent_title = parent.get_object().get('/T') if parent else None
        name = str(title or parent_title or '')
        # f1_1[0] and f1_01[0] are field 1. Do not keep the widget index digit.
        match = __import__('re').search(r'f1_0*(\d+)', name)
        if match:
            out[int(match.group(1))] = [float(x) for x in annot.get('/Rect')]
    return out


def _baseline(rect, font_size=9):
    cap = font_size * 0.72
    return rect[1] + (rect[3] - rect[1] - cap) / 2


def _money(n):
    n = int(round(n or 0))
    if n < 0:
        return f"({abs(n):,})"
    return f"{n:,}"


def fill_8995(year, model, identity):
    widgets = _widgets(year)
    draws = []

    def put(num, value, align='left'):
        rect = widgets.get(num)
        if not rect or value in (None, ''):
            return
        text = str(value)
        if align == 'right':
            x = rect[2] - stringWidth(text, 'Helvetica', 9) - 2
        else:
            x = rect[0] + 2
        draws.append((x, _baseline(rect), text, 9))

    # Field numbers differ only by zero-padding; integer extraction handles both.
    put(1, identity['name'])
    put(2, identity['ssn'])
    put(3, identity.get('trade_name') or identity['name'])
    put(4, identity['ssn'])
    put(5, _money(model['qbi']), align='right')
    lines = model['lines']
    # Line amounts sit in fields 18 through 33 on these revisions.
    for offset, key in enumerate(
        ['2', '3', '4', '5', '6', '7', '8', '9', '10', '11', '12', '13', '14', '15', '16', '17'],
        start=18,
    ):
        if key in ('16', '17'):
            put(offset, _money(0), align='right')
        else:
            put(offset, _money(lines[key]), align='right')

    buf = BytesIO()
    canvas = Canvas(buf, pagesize=(612, 792))
    for x, y, text, fs in draws:
        canvas.setFont('Helvetica', fs)
        canvas.drawString(x, y, text)
    canvas.showPage()
    canvas.save()

    reader = PdfReader(str(FORMS / f'f8995_{year}.pdf'))
    writer = PdfWriter(clone_from=reader)
    page = writer.pages[0]
    if '/Annots' in page:
        page[NameObject('/Annots')] = ArrayObject()
    overlay = PdfReader(BytesIO(buf.getvalue()))
    page.merge_page(overlay.pages[0])
    out = BytesIO()
    writer.write(out)
    return out.getvalue()
