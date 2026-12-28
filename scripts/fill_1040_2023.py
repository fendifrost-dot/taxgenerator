"""Standalone 2023 Form 1040 filler.

Built from the official 2023 IRS PDF AcroForm widgets and printed labels.
This is not a 2024 variant: 2023 leaf names sit one field off from 2024
on the page-1 money column (2023 Line 8 is f1_52_0; 2024 Line 8 is f1_53_0).
"""
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, ArrayObject
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase.pdfmetrics import stringWidth

REPO = Path(__file__).parent.parent
PDF_IN = REPO / 'public' / 'irs-forms' / '1040_2023.pdf'

_WIDGETS = None


def _extract_widgets():
    global _WIDGETS
    if _WIDGETS is not None:
        return _WIDGETS
    out = []
    reader = PdfReader(str(PDF_IN))
    for pg_idx, page in enumerate(reader.pages[:2]):
        annots = page.get('/Annots', [])
        if hasattr(annots, 'get_object'):
            annots = annots.get_object()
        for annot_ref in annots:
            annot = annot_ref.get_object() if hasattr(annot_ref, 'get_object') else annot_ref
            if annot.get('/Subtype') != '/Widget':
                continue
            rect = annot.get('/Rect')
            if not rect:
                continue
            names = []
            current = annot
            seen = 0
            while current is not None and seen < 12:
                title = current.get('/T')
                if title is not None:
                    names.append(str(title))
                parent = current.get('/Parent')
                current = parent.get_object() if hasattr(parent, 'get_object') else parent
                seen += 1
            full = '.'.join(reversed(names))
            leaf = full.split('.')[-1].replace('[', '_').replace(']', '') if full else ''
            flags = int(annot.get('/Ff') or 0)
            if not flags and annot.get('/Parent'):
                flags = int(annot.get('/Parent').get_object().get('/Ff') or 0)
            out.append({
                'page': pg_idx + 1,
                'leaf': leaf,
                'full': full,
                'rect': [float(x) for x in rect],
                'is_comb': bool(flags & (1 << 24)),
            })
    _WIDGETS = out
    return out


def find_widget(page, leaf):
    for widget in _extract_widgets():
        if widget['page'] == page and widget['leaf'] == leaf:
            return widget
    return None


# Verified against 2023 printed labels and widget rects.
FIELD_MAP_2023 = {
    'name.first': 'p1.f1_04_0',
    'name.last':  'p1.f1_05_0',
    'name.ssn':   'p1.f1_06_0',
    'addr.street': 'p1.f1_10_0',
    'addr.apt':    'p1.f1_11_0',
    'addr.city':   'p1.f1_12_0',
    'addr.state':  'p1.f1_13_0',
    'addr.zip':    'p1.f1_14_0',
    'fs.single': 'p1.c1_3_0',
    'fs.mfj':    'p1.c1_3_2',
    'fs.mfs':    'p1.c1_3_3',
    'fs.hoh':    'p1.c1_3_1',
    'fs.qss':    'p1.c1_3_4',
    'p1.L8':  'p1.f1_52_0',
    'p1.L9':  'p1.f1_53_0',
    'p1.L10': 'p1.f1_54_0',
    'p1.L11': 'p1.f1_55_0',
    'p1.L12': 'p1.f1_56_0',
    'p1.L13': 'p1.f1_57_0',
    'p1.L14': 'p1.f1_58_0',
    'p1.L15': 'p1.f1_59_0',
    'p2.L16': 'p2.f2_02_0',
    'p2.L18': 'p2.f2_04_0',
    'p2.L22': 'p2.f2_08_0',
    'p2.L23': 'p2.f2_09_0',
    'p2.L24': 'p2.f2_10_0',
    'p2.L37': 'p2.f2_28_0',
}

FS_KEYS = {
    'single': 'fs.single',
    'mfj': 'fs.mfj',
    'mfs': 'fs.mfs',
    'hoh': 'fs.hoh',
    'qss': 'fs.qss',
}


def baseline_for(rect, font_size=10):
    cap = font_size * 0.72
    return rect[1] + (rect[3] - rect[1] - cap) / 2


def text_draw(rect, value, align='left', x_pad=4, font_size=10):
    if value is None or value == '':
        return None
    text = str(value)
    text_w = stringWidth(text, 'Helvetica', font_size)
    if align == 'right':
        x = rect[2] - text_w - x_pad
    elif align == 'center':
        x = (rect[0] + rect[2]) / 2 - text_w / 2
    else:
        x = rect[0] + x_pad
    return (x, baseline_for(rect, font_size), text, font_size)


def comb_draws(rect, value, font_size=10):
    """Place SSN digits in the 2023 comb. Dashes split the box 3-2-4."""
    digits = ''.join(c for c in str(value) if c.isdigit())
    total_w = rect[2] - rect[0]
    x0 = rect[0]
    y = baseline_for(rect, font_size)
    # 2023 SSN box is the same 469-576 span used on later 1040s.
    center_fracs = [0.050, 0.151, 0.252, 0.395, 0.450, 0.640, 0.743, 0.846, 0.949]
    out = []
    for i, ch in enumerate(digits[:len(center_fracs)]):
        cx = x0 + center_fracs[i] * total_w
        char_w = stringWidth(ch, 'Helvetica', font_size)
        out.append((cx - char_w / 2, y, ch, font_size))
    return out


def fmt_money(n):
    if n is None or n == 0:
        return ''
    if n < 0:
        return f"({abs(int(round(n))):,})"
    return f"{int(round(n)):,}"


def fill_1040_2023(d):
    """Fill Form 1040 (2023) page 1 + page 2."""
    _extract_widgets()
    page1 = []
    page2 = []

    def widget_for(key):
        spec = FIELD_MAP_2023[key]
        page_str, leaf = spec.split('.', 1)
        return find_widget(int(page_str[1:]), leaf)

    def put_text(field_key, value, align='left', x_pad=4, fs=10):
        widget = widget_for(field_key)
        if not widget:
            raise KeyError(f'2023 Form 1040 widget missing for {field_key}')
        draw = text_draw(widget['rect'], value, align=align, x_pad=x_pad, font_size=fs)
        if draw is None:
            return
        (page2 if widget['page'] == 2 else page1).append(draw)

    def put_comb(field_key, value, fs=10):
        widget = widget_for(field_key)
        if not widget:
            raise KeyError(f'2023 Form 1040 widget missing for {field_key}')
        (page2 if widget['page'] == 2 else page1).extend(comb_draws(widget['rect'], value, fs))

    def put_check(field_key):
        widget = widget_for(field_key)
        if not widget:
            raise KeyError(f'2023 Form 1040 widget missing for {field_key}')
        r = widget['rect']
        (page2 if widget['page'] == 2 else page1).append((r[0] + 1, r[1] + 1, 'X', 11))

    put_text('name.first', d['name_first'])
    put_text('name.last', d['name_last'])
    put_comb('name.ssn', d['ssn'])
    put_text('addr.street', d['address'])
    put_text('addr.city', d['city'])
    put_text('addr.state', d['state'])
    put_text('addr.zip', d['zip'])

    fs = d.get('filing_status')
    if fs not in FS_KEYS:
        raise ValueError(f'2023 Form 1040 filing_status is unknown: {fs!r}')
    put_check(FS_KEYS[fs])
    digital = str(d.get('digital_assets') or '').lower()
    if digital == 'yes':
        page1.append((505.0, 508.0, 'X', 11))
    elif digital == 'no':
        page1.append((541.0, 508.0, 'X', 11))

    put_text('p1.L8', fmt_money(d['net_profit']), align='right', x_pad=2)
    put_text('p1.L9', fmt_money(d['net_profit']), align='right', x_pad=2)
    put_text('p1.L10', fmt_money(d['half_se']), align='right', x_pad=2)
    put_text('p1.L11', fmt_money(d['agi']), align='right', x_pad=2)
    put_text('p1.L12', fmt_money(d['std_ded']), align='right', x_pad=2)
    if d.get('qbi'):
        put_text('p1.L13', fmt_money(d['qbi']), align='right', x_pad=2)
    put_text('p1.L14', fmt_money(d['std_ded'] + (d.get('qbi') or 0)), align='right', x_pad=2)
    put_text('p1.L15', fmt_money(d['taxable']), align='right', x_pad=2)

    put_text('p2.L16', fmt_money(d['fed_tax']), align='right', x_pad=2)
    put_text('p2.L18', fmt_money(d['fed_tax']), align='right', x_pad=2)
    put_text('p2.L22', fmt_money(d['fed_tax']), align='right', x_pad=2)
    put_text('p2.L23', fmt_money(d['sch2_total']), align='right', x_pad=2)
    put_text('p2.L24', fmt_money(d['total_tax']), align='right', x_pad=2)
    put_text('p2.L37', fmt_money(d['total_tax']), align='right', x_pad=2)
    if d.get('occupation'):
        # 2023 signature-block "Your occupation".
        page2.append((327.0, 305.0, str(d['occupation']), 9))

    return _merge_overlays(PDF_IN, {0: page1, 1: page2})


def _make_overlay(width, height, draws):
    buf = BytesIO()
    canvas = Canvas(buf, pagesize=(width, height))
    for x, y, text, fs in draws:
        canvas.setFont('Helvetica', fs)
        canvas.drawString(x, y, str(text))
    canvas.showPage()
    canvas.save()
    return buf.getvalue()


def _merge_overlays(pdf_path, page_overlays):
    reader = PdfReader(str(pdf_path))
    writer = PdfWriter(clone_from=reader)
    for page in writer.pages:
        if '/Annots' in page:
            annots = page['/Annots']
            if hasattr(annots, 'get_object'):
                annots = annots.get_object()
            kept = ArrayObject()
            for annot_ref in annots:
                annot = annot_ref.get_object() if hasattr(annot_ref, 'get_object') else annot_ref
                if annot.get('/Subtype') != '/Widget':
                    kept.append(annot_ref)
            page[NameObject('/Annots')] = kept
    for page_idx, draws in page_overlays.items():
        if not draws:
            continue
        overlay = PdfReader(BytesIO(_make_overlay(612, 792, draws)))
        if page_idx < len(writer.pages):
            writer.pages[page_idx].merge_page(overlay.pages[0])
    if '/AcroForm' in writer._root_object:
        acro = writer._root_object['/AcroForm']
        if hasattr(acro, 'get_object'):
            acro = acro.get_object()
        if '/XFA' in acro:
            del acro[NameObject('/XFA')]
    out = BytesIO()
    writer.write(out)
    return out.getvalue()
