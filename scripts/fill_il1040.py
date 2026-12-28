"""Fill an original Illinois Form IL-1040 for 2023, 2024, or 2025.

Each year uses that year's official Illinois Department of Revenue PDF.
Widgets are looked up by the form's own /T names and, for radio buttons,
by appearance name and rect. Full-year residents leave the nonresident and
part-year boxes unchecked.
"""
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, ArrayObject
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase.pdfmetrics import stringWidth

REPO = Path(__file__).parent.parent
FORMS = REPO / 'public' / 'irs-forms'

_WIDGETS = {}


def _extract_widgets(year):
    if year in _WIDGETS:
        return _WIDGETS[year]
    pdf = FORMS / f'il1040_{year}.pdf'
    out = []
    reader = PdfReader(str(pdf))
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
            title = annot.get('/T')
            parent = annot.get('/Parent')
            parent_title = parent.get_object().get('/T') if parent else None
            name = str(title or parent_title or '')
            appearance = None
            ap = annot.get('/AP')
            if ap and ap.get('/N'):
                keys = [str(k) for k in ap.get('/N').keys() if str(k) != '/Off']
                appearance = keys[0].lstrip('/') if keys else None
            out.append({
                'page': pg_idx + 1,
                'name': name,
                'rect': [float(x) for x in rect],
                'appearance': appearance,
            })
    _WIDGETS[year] = out
    return out


def find_widget(year, page, name, appearance=None, x_target=None):
    for widget in _extract_widgets(year):
        if widget['page'] != page or widget['name'] != name:
            continue
        if appearance is not None and (widget['appearance'] or '').lower() != appearance.lower():
            continue
        if x_target is not None and abs(widget['rect'][0] - x_target) > 3:
            continue
        return widget
    return None


def baseline_for(rect, font_size=10):
    cap = font_size * 0.72
    return rect[1] + (rect[3] - rect[1] - cap) / 2


def text_draw(rect, value, align='left', x_pad=3, font_size=9):
    if value is None or value == '':
        return None
    text = str(value)
    text_w = stringWidth(text, 'Helvetica', font_size)
    if align == 'right':
        x = rect[2] - text_w - x_pad
    else:
        x = rect[0] + x_pad
    return (x, baseline_for(rect, font_size), text, font_size)


def fmt_money(n):
    if n is None:
        return ''
    n = int(round(n))
    if n < 0:
        return f"({abs(n):,})"
    return f"{n:,}"


# Identity widget names differ on the 2025 form.
IDENTITY = {
    2023: {
        'first': 'Your first name and initial',
        'last': 'Your last name',
        'ssn': 'Your social security number',
        'street': 'Mailing address (See instructions if foreign address)',
        'apt': 'Apartment number',
        'city': 'City',
        'state': 'State',
        'zip': 'ZIP or Postal Code',
        'filing': 'Filing status',
        'single': 'Single',
        'birth': 'Year of birth',
        'county': 'County, (Illinois only)',
    },
    2024: {
        'first': 'Your first name and initial',
        'last': 'Your last name',
        'ssn': 'Your social security number',
        'street': 'Mailing address (See instructions if foreign address)',
        'apt': 'Apartment number',
        'city': 'City',
        'state': 'State',
        'zip': 'ZIP or Postal Code',
        'filing': 'Filing status',
        'single': 'Single',
        'birth': 'Year of birth',
        'county': 'County, (Illinois only)',
    },
    2025: {
        'first': 'step1-A-firstnamemi',
        'last': 'step1-A-lastname',
        'ssn': 'step1-A-ssn',
        'street': 'step1-A-mailingaddress',
        'apt': 'step1-A-aptno',
        'city': 'step1-A-city',
        'state': 'step1-A-state',
        'zip': 'step1-A-zip',
        'filing': 'filing_status',
        'single': 'single',
        'birth': 'Step1-A-dob',
        'county': 'step1-A-county',
    },
}

# Page 1 money widgets shared across years, keyed by IL-1040 line.
PAGE1_MONEY = {
    '1': 'Federally adjusted income',
    '2': 'Federally tax-exempt interest',
    '3': 'Other additions',
    '4': 'Total income',
    '5': {2023: 'Social security benefits', 2024: 'Social security benefits', 2025: 'step3-5'},
    '6': {2023: 'Illinois income tax overpayment', 2024: 'Illinois income tax overpayment', 2025: 'step3-6'},
    '7': {2023: 'Other subtractions', 2024: 'Other subtractions', 2025: 'step3-7'},
    '8': 'Total of your subtractions',
    '9': 'Illinois base income',
    '10a': 'Exemption amount',
    '10b': '65 or older exemption amount',
    '10c': 'Legally blind exemption amount',
    '10d': 'Claiming dependents',
    '10': 'Exemption allowance',
    '11': 'Illinois net income from Schedule NR',
    '12': 'Multiply residency rate',
    '13': 'Recapture of investment tax credits',
    '14': 'Income tax',
    '15': 'Income tax paid to another state',
    '16': 'Schedule ICR',
    '17': 'Credit amount from Schedule 1299-C',
    '18': 'Total of your credits',
    '19': 'Tax after nonrefundable credits',
    '20': 'Household employment tax',
    '21': 'Use tax',
    '22': 'Compassionate Use of Medical Cannabis Program Act',
    '23': 'Total Tax',
}


def _money_name(spec, year):
    if isinstance(spec, dict):
        return spec[year]
    return spec


def fill_il1040(model, identity):
    year = int(model['taxYear'])
    if year not in IDENTITY:
        raise ValueError(f'No IL-1040 filler for {year}')
    names = IDENTITY[year]
    page1, page2 = [], []

    def put(page, name, value, align='left', appearance=None):
        widget = find_widget(year, page, name, appearance=appearance)
        if not widget:
            raise KeyError(f'IL-1040 {year} widget missing: page {page} {name}')
        draw = text_draw(widget['rect'], value, align=align)
        if draw:
            (page2 if page == 2 else page1).append(draw)

    def check(page, name, appearance):
        widget = find_widget(year, page, name, appearance=appearance)
        if not widget:
            raise KeyError(f'IL-1040 {year} checkbox missing: {name} {appearance}')
        r = widget['rect']
        (page2 if page == 2 else page1).append((r[0] + 1, r[1] + 1, 'X', 10))

    put(1, names['first'], identity['name_first'])
    put(1, names['last'], identity['name_last'])
    put(1, names['ssn'], identity['ssn'])
    put(1, names['street'], identity['address'])
    if identity.get('apt'):
        put(1, names['apt'], identity['apt'])
    put(1, names['city'], identity['city'])
    put(1, names['state'], identity['state'])
    put(1, names['zip'], identity['zip'])
    if year == 2025 and identity.get('date_of_birth'):
        put(1, names['birth'], identity['date_of_birth'])
    elif identity.get('birth_year'):
        put(1, names['birth'], identity['birth_year'])
    if identity.get('county'):
        put(1, names['county'], identity['county'])
    fs = identity.get('filing_status')
    if fs != 'single':
        raise ValueError(
            f'IL-1040 filler currently checks Single only; filing_status={fs!r} '
            'was not invented and is not mapped yet'
        )
    check(1, names['filing'], names['single'])

    lines = model['lines']
    spine = ['1', '4', '8', '9', '10a', '10', '11', '12', '14', '19', '23']
    for lid in spine:
        put(1, _money_name(PAGE1_MONEY[lid], year), fmt_money(lines[lid]), align='right')
    for lid in ('2', '3', '5', '6', '7', '10b', '10c', '10d', '13', '15', '16', '17', '18', '20', '21', '22'):
        if lines.get(lid):
            put(1, _money_name(PAGE1_MONEY[lid], year), fmt_money(lines[lid]), align='right')

    put(2, 'Total tax from Page 1', fmt_money(model['page2']['24']), align='right')
    if year == 2023:
        put(2, 'Total payments and refundable credit', fmt_money(model['total_payments']), align='right')
        if model['amount_owed']:
            put(2, 'If Line 24 is greater', fmt_money(model['amount_owed']), align='right')
    else:
        put(2, 'Total payments and refundable credit', fmt_money(model['total_payments']), align='right')
        if model['amount_owed']:
            put(2, 'If Line 24 is greater', fmt_money(model['amount_owed']), align='right')
    if model['amount_owed']:
        put(2, 'Amount you owe', fmt_money(model['amount_owed']), align='right')
    if model['overpayment']:
        put(2, 'Overpayment amount', fmt_money(model['overpayment']), align='right')

    return _merge(FORMS / f'il1040_{year}.pdf', {0: page1, 1: page2})


def _make_overlay(draws):
    buf = BytesIO()
    canvas = Canvas(buf, pagesize=(612, 792))
    for x, y, text, fs in draws:
        canvas.setFont('Helvetica', fs)
        canvas.drawString(x, y, str(text))
    canvas.showPage()
    canvas.save()
    return buf.getvalue()


def _merge(pdf_path, overlays):
    reader = PdfReader(str(pdf_path))
    writer = PdfWriter(clone_from=reader)
    for page in writer.pages:
        if '/Annots' not in page:
            continue
        annots = page['/Annots']
        if hasattr(annots, 'get_object'):
            annots = annots.get_object()
        kept = ArrayObject()
        for annot_ref in annots:
            annot = annot_ref.get_object() if hasattr(annot_ref, 'get_object') else annot_ref
            if annot.get('/Subtype') != '/Widget':
                kept.append(annot_ref)
        page[NameObject('/Annots')] = kept
    for idx, draws in overlays.items():
        if not draws:
            continue
        overlay = PdfReader(BytesIO(_make_overlay(draws)))
        writer.pages[idx].merge_page(overlay.pages[0])
    if '/AcroForm' in writer._root_object:
        acro = writer._root_object['/AcroForm']
        if hasattr(acro, 'get_object'):
            acro = acro.get_object()
        if '/XFA' in acro:
            del acro[NameObject('/XFA')]
    out = BytesIO()
    writer.write(out)
    return out.getvalue()
