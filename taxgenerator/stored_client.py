"""Build a generator config from CC Tax stored client + draft return rows.

Only facts present on the client row or in tax_returns.workflow_state are
used. Mixed expenses stay unallocated when no business-use percentage is
stored. Personal rows stay nondeductible. Missing identity stays missing.
"""
import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

from .config import ConfigError, validate_config
from .vehicle import ACTUAL_VEHICLE_CATEGORIES, apply_standard_mileage, vehicle_config


BUSINESS_LINE = {
    'Marketing & Advertising': 'advertising',
    'Contractors / 1099 Labor': 'contract_labor',
    'Legal, CPA & Professional Fees': 'legal_professional',
    'Business Insurance & Licenses': 'insurance',
    'Travel (Flights, Hotels, Rides)': 'travel',
    'Office Supplies & Equipment': 'office',
}

# 100% business-use rows. Vehicle categories use actual costs on Schedule C
# line 9. No mileage is stored, so standard mileage is not added.
BUSINESS_100_LINE = {
    'Home / Office Rent & Lease': 'rent_other',
    'Utilities (Electric, Gas, Water)': 'utilities',
    'Car & Gas (Fuel)': 'car_truck',
    'Vehicle Repairs, Oil & Tires': 'car_truck',
    'Auto Insurance, Tolls & Parking': 'car_truck',
    'Office Supplies & Equipment': 'office',
}


def _supabase_env():
    url = os.environ.get('VITE_SUPABASE_URL') or os.environ.get('SUPABASE_URL')
    key = (
        os.environ.get('SUPABASE_SERVICE_ROLE_KEY')
        or os.environ.get('VITE_SUPABASE_PUBLISHABLE_KEY')
        or os.environ.get('SUPABASE_ANON_KEY')
    )
    if not url or not key:
        raise ConfigError(
            'CC Tax database is not configured. Set VITE_SUPABASE_URL and a Supabase key.'
        )
    return url.rstrip('/'), key


def _get(table, query):
    url, key = _supabase_env()
    req = urllib.request.Request(
        f'{url}/rest/v1/{table}?{query}',
        headers={
            'apikey': key,
            'Authorization': f'Bearer {key}',
            'Accept': 'application/json',
        },
    )
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode())


def load_stored_client(client_id, year):
    """Load one CC Tax client and one tax-year draft into a generator config."""
    clients = _get('clients', f'id=eq.{urllib.parse.quote(client_id)}&select=*')
    if not clients:
        raise ConfigError(f'No CC Tax client {client_id}')
    client = clients[0]
    returns = _get(
        'tax_returns',
        f'client_id=eq.{urllib.parse.quote(client_id)}&tax_year=eq.{int(year)}&select=*',
    )
    if not returns:
        raise ConfigError(f'No CC Tax tax return for client {client_id} year {year}')
    return config_from_stored(client, returns[0], year)


def config_from_stored(client, tax_return, year):
    wf = tax_return.get('workflow_state') or {}
    if isinstance(wf, str):
        wf = json.loads(wf)
    filer_block = wf.get('filer') or {}
    filing_status = client.get('filing_status') or filer_block.get('filing_status')
    income_rows = wf.get('manual_income') or []
    expense_rows = wf.get('entered_expenses') or []

    gross = 0
    for row in income_rows:
        if row.get('type') == 'business_income':
            gross += int(row.get('amount') or 0)

    schedule_c = {'gross_receipts': gross}
    part_v = []
    unallocated = []
    vehicle_rows_100 = 0
    vehicle_rows_other = 0
    vehicle_categories = ACTUAL_VEHICLE_CATEGORIES
    vehicle = vehicle_config(wf)
    use_standard = (
        vehicle['vehicle_method'] == 'standard_mileage'
        and vehicle['business_miles'] is not None
    )
    for row in expense_rows:
        treatment = row.get('treatment')
        amount = int(row.get('amount') or 0)
        category = row.get('category') or ''
        if treatment == 'personal_not_deductible':
            continue
        if treatment == 'mixed_unallocated':
            unallocated.append(category)
            continue
        if treatment == 'business_or_asset':
            unallocated.append(category)
            continue
        if treatment == 'business_meals_50pct_rule':
            # Notes say the sheet amount is the meal total; the 50% rule applies.
            schedule_c['meals_50pct'] = schedule_c.get('meals_50pct', 0) + (amount // 2)
            continue
        if treatment == 'business_100pct':
            percent = row.get('business_use_percent')
            if percent is None or int(percent) != 100:
                unallocated.append(category)
                if category in vehicle_categories:
                    vehicle_rows_other += 1
                continue
            if category in vehicle_categories:
                vehicle_rows_100 += 1
                if use_standard:
                    # Standard mileage replaces actual vehicle costs.
                    continue
            line = BUSINESS_100_LINE.get(category)
            if line:
                schedule_c[line] = schedule_c.get(line, 0) + amount
            else:
                part_v.append({'description': category, 'amount': amount})
            continue
        if treatment == 'business':
            line = BUSINESS_LINE.get(category)
            if line:
                schedule_c[line] = schedule_c.get(line, 0) + amount
            else:
                part_v.append({'description': category, 'amount': amount})
            continue
        unallocated.append(category or treatment or 'unknown')

    if part_v:
        schedule_c['part_v_other'] = part_v
    if vehicle_rows_100 and not vehicle_rows_other:
        schedule_c['vehicle_no_personal_use'] = True
    schedule_c['vehicle_method'] = vehicle['vehicle_method']
    if vehicle['business_miles'] is not None:
        schedule_c['business_miles'] = vehicle['business_miles']
    if vehicle['commuting_miles'] not in (None, ''):
        schedule_c['commuting_miles'] = int(vehicle['commuting_miles'])
    if vehicle['other_miles'] not in (None, ''):
        schedule_c['other_miles'] = int(vehicle['other_miles'])
    if vehicle['vehicle_placed_in_service']:
        schedule_c['vehicle_placed_in_service'] = vehicle['vehicle_placed_in_service']
    if use_standard:
        apply_standard_mileage(schedule_c, year)

    nested_sc = wf.get('schedule_c') if isinstance(wf.get('schedule_c'), dict) else {}
    made_1099 = _yes_no(wf.get('made_payments_requiring_1099', nested_sc.get('made_payments_requiring_1099')))
    filed_1099 = _yes_no(wf.get('filed_required_1099s', nested_sc.get('filed_required_1099s')))
    if made_1099:
        schedule_c['made_payments_requiring_1099'] = made_1099
        if made_1099 == 'yes' and filed_1099:
            schedule_c['filed_required_1099s'] = filed_1099

    header_sc = {}
    business_code = _stored(wf, nested_sc, 'business_code')
    if business_code not in (None, ''):
        header_sc['naics_code'] = str(business_code).strip()
    biz_address = _stored(wf, nested_sc, 'business_address_street')
    if biz_address not in (None, ''):
        header_sc['biz_address'] = str(biz_address).strip()
    biz_csz = _stored(wf, nested_sc, 'business_address_city_state_zip')
    if biz_csz not in (None, ''):
        header_sc['biz_csz'] = str(biz_csz).strip()
    at_risk = _bool(wf.get('all_investment_at_risk', nested_sc.get('all_investment_at_risk')))
    if at_risk is not None:
        header_sc['all_investment_at_risk'] = at_risk
    for src_key in (
        'another_vehicle_personal_use',
        'vehicle_evidence',
        'vehicle_evidence_written',
    ):
        answer = _yes_no(wf.get(src_key, nested_sc.get(src_key)))
        if answer:
            header_sc[src_key] = answer

    birth_year = None
    date_of_birth = None
    dob = client.get('date_of_birth')
    if dob:
        raw = str(dob)
        birth_year = raw[:4]
        if len(raw) >= 10 and raw[4] == '-':
            date_of_birth = f'{raw[5:7]}/{raw[8:10]}/{raw[0:4]}'
    filer_block_birth = filer_block.get('birth_year')
    if filer_block_birth:
        birth_year = str(filer_block_birth)
    county = filer_block.get('county') or (wf.get('illinois') or {}).get('county')

    cfg = {
        'client_id': str(client.get('id')),
        'display_name': f"{client.get('first_name', '')} {client.get('last_name', '')}".strip(),
        'filer': {
            'first_name': client.get('first_name') or '',
            'last_name': client.get('last_name') or '',
            'ssn': None,
            'filing_status': filing_status,
            'occupation': client.get('occupation'),
            'birth_year': birth_year,
            'date_of_birth': date_of_birth,
        },
        'digital_assets': wf.get('digital_assets') or filer_block.get('digital_assets'),
        'address': {
            'street': client.get('street_address'),
            'city': client.get('city'),
            'state': client.get('state'),
            'zip': client.get('zip'),
        },
        'schedule_c': {
            'principal_business': client.get('occupation') or '',
            **({
                'made_payments_requiring_1099': schedule_c['made_payments_requiring_1099']
            } if schedule_c.get('made_payments_requiring_1099') else {}),
            **({
                'filed_required_1099s': schedule_c['filed_required_1099s']
            } if schedule_c.get('filed_required_1099s') else {}),
            **header_sc,
        },
        'years': {int(year): {'schedule_c': schedule_c}},
        'illinois': {'exemption_persons': 1, 'county': county},
        '_unallocated_expenses': unallocated,
        '_source': 'cc_tax_store',
    }
    return validate_config(cfg)


def _stored(wf, nested_sc, key):
    if key in wf:
        return wf.get(key)
    return nested_sc.get(key)


def _yes_no(value):
    if value is None:
        return None
    text = str(value).strip().lower()
    return text if text in ('yes', 'no') else None


def _bool(value):
    if value is True or value is False:
        return value
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in ('true', 'yes', '1'):
        return True
    if text in ('false', 'no', '0'):
        return False
    return None


def apply_generation_ssn(cfg, ssn_file=None):
    """Apply an SSN supplied at generation time. Never reads one from the repo.

    Sources, in order: --ssn-file outside the repository, then TAXGENERATOR_SSN.
    The value is not printed.
    """
    raw = None
    if ssn_file:
        path = Path(ssn_file).expanduser().resolve()
        repo = Path(__file__).resolve().parent.parent
        if path == repo or repo in path.parents:
            raise ConfigError('SSN file must be outside the repository')
        if not path.is_file():
            raise ConfigError('SSN file was not found')
        raw = path.read_text().strip()
    elif os.environ.get('TAXGENERATOR_SSN'):
        raw = os.environ['TAXGENERATOR_SSN'].strip()
    if not raw:
        return cfg
    digits = ''.join(ch for ch in raw if ch.isdigit())
    if len(digits) != 9:
        raise ConfigError('Supplied SSN must contain 9 digits')
    cfg['filer']['ssn'] = f'{digits[:3]}-{digits[3:5]}-{digits[5:]}'
    return cfg
