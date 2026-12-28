"""Client config loader + validator. Reads JSON, normalizes fields, and
returns a typed dict suitable for the rest of the pipeline.

Draft configs may omit SSN, filing status, and address. Those fields stay
unknown; they are never filled with invented values. Packet generation
requires a complete identity."""
import json
from pathlib import Path

from .tax_tables import normalize_filing_status, FILING_STATUSES


REQUIRED_TOP_LEVEL = {'client_id', 'filer', 'years'}
REQUIRED_FILER_DRAFT = {'first_name', 'last_name'}
REQUIRED_FILER_IDENTITY = {'ssn', 'filing_status'}
REQUIRED_ADDR = {'street', 'city', 'state', 'zip'}


class ConfigError(ValueError):
    pass


def _blank_to_none(value):
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return value


def load_client(path):
    """Load a client JSON file from disk and validate it."""
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"Client config not found: {path}")
    with open(p) as f:
        cfg = json.load(f)
    return validate_config(cfg)


def missing_identity_fields(cfg):
    """Return identity fields that are still unknown. Does not invent values."""
    missing = []
    filer = cfg.get('filer') or {}
    addr = cfg.get('address') or {}
    for key in ('first_name', 'last_name', 'ssn', 'filing_status'):
        if not _blank_to_none(filer.get(key)):
            missing.append(f'filer.{key}')
    for key in REQUIRED_ADDR:
        if not _blank_to_none(addr.get(key)):
            missing.append(f'address.{key}')
    fs = filer.get('filing_status')
    if fs in ('mfj', 'mfs') and not cfg.get('spouse'):
        missing.append('spouse')
    return missing


def identity_complete(cfg):
    return not missing_identity_fields(cfg)


def require_complete_identity(cfg):
    missing = missing_identity_fields(cfg)
    if missing:
        raise ConfigError(
            "Cannot generate a return packet while identity is incomplete. "
            f"Unknown fields: {', '.join(missing)}. "
            "Load the client as a draft until those values are known."
        )


def validate_config(cfg):
    """Validate a parsed config dict and normalize fields.

    SSN, filing status, and address are optional so a draft can be loaded
    before those values are known. Empty strings are treated as unknown.
    """
    missing = REQUIRED_TOP_LEVEL - set(cfg.keys())
    if missing:
        raise ConfigError(f"Missing required top-level keys: {missing}")

    # Filer
    filer = dict(cfg.get('filer') or {})
    miss = REQUIRED_FILER_DRAFT - set(filer.keys())
    if miss:
        raise ConfigError(f"filer missing keys: {miss}")
    if not _blank_to_none(filer.get('first_name')) or not _blank_to_none(filer.get('last_name')):
        raise ConfigError("filer first_name and last_name are required")

    filer['ssn'] = _blank_to_none(filer.get('ssn'))
    raw_status = _blank_to_none(filer.get('filing_status'))
    if raw_status:
        filer['filing_status'] = normalize_filing_status(raw_status)
        fs = filer['filing_status']
        if fs in ('mfj', 'mfs') and not cfg.get('spouse'):
            raise ConfigError(f"filing_status={fs!r} requires a spouse block")
    else:
        filer['filing_status'] = None
    cfg['filer'] = filer

    # Address — optional on drafts; if any part is present, keep the rest unknown
    addr = dict(cfg.get('address') or {})
    for key in list(addr.keys()):
        if isinstance(addr[key], str):
            addr[key] = addr[key].strip()
    cfg['address'] = addr

    # Years
    years = cfg.get('years', {})
    if not years:
        raise ConfigError("At least one tax year must be present in 'years'")
    # JSON keys are strings — normalize to int where used
    cfg['years'] = {int(y): data for y, data in years.items()}

    # Defaults for optional sections
    cfg.setdefault('spouse', None)
    cfg.setdefault('dependents', [])
    cfg.setdefault('schedule_c', None)
    cfg.setdefault('other_income', {})
    cfg.setdefault('payments', {})
    # Optional Form 1040-X column-A source: figures as actually filed on the
    # original return. When present, compute_amendment uses these for column A
    # instead of recomputing the original. See _resolve_as_filed in compute.py.
    cfg.setdefault('as_filed', None)
    # Optional Illinois data blocks (state amendment path — see state_il.py).
    # `illinois`: IL-specific figures (exemption persons, additions/subtractions,
    # IL payments, use tax). `il_as_filed`: the original IL return's figures
    # (overpayment on Line 32, total tax) used for the IL-1040-X reconciliation.
    cfg.setdefault('illinois', None)
    cfg.setdefault('il_as_filed', None)

    # Defaults inside other_income
    oi_defaults = {
        'w2_wages': 0, 'taxable_interest': 0, 'ordinary_dividends': 0,
        'qualified_dividends': 0, 'ira_distributions': 0, 'ira_taxable': 0,
        'pensions': 0, 'pensions_taxable': 0,
        'social_security': 0, 'social_security_taxable': 0,
        'capital_gain_loss': 0,
    }
    for k, v in oi_defaults.items():
        cfg['other_income'].setdefault(k, v)

    # Remember an explicit QBI amount, including an explicit zero, so the
    # automatic Form 8995 computation does not replace a stored figure.
    cfg['_qbi_explicit'] = 'qbi_deduction' in (cfg.get('payments') or {})

    # Defaults inside payments
    pay_defaults = {
        'federal_withholding': 0, 'estimated_payments': 0,
        'earned_income_credit': 0, 'child_tax_credit': 0,
        'qbi_deduction': 0, 'additional_deductions_sch1a': 0,
        'use_itemized_deductions': False, 'itemized_deductions_total': 0,
    }
    for k, v in pay_defaults.items():
        cfg['payments'].setdefault(k, v)

    return cfg


def has_schedule_c(cfg):
    return cfg.get('schedule_c') is not None


def get_year_data(cfg, year):
    """Get the per-year financial data for a tax year. Raises if not present."""
    if year not in cfg['years']:
        raise ConfigError(f"No data for tax year {year} in client config "
                          f"(available: {list(cfg['years'].keys())})")
    return cfg['years'][year]
