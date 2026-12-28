"""CLI entry point: python3 -m taxgenerator [args]"""
import sys
import argparse
from pathlib import Path

from .config import (
    load_client, ConfigError, identity_complete, missing_identity_fields,
    require_complete_identity,
)
from .forms import (generate_packet, generate_amendment_packet,
                    generate_il_amendment_packet, generate_il1040_packet)
from .stored_client import load_stored_client, apply_generation_ssn

PACKET_YEARS = (2023, 2024, 2025)
SUPPORTED_YEARS = (2023, 2024, 2025)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog='python3 -m taxgenerator',
        description='Generate a federal tax return packet from a client JSON config.',
    )
    parser.add_argument('--client', default=None,
                        help='Path to client JSON config. In --amend mode this is '
                             'the CORRECTED (amended) config.')
    parser.add_argument('--client-id', default=None,
                        help='CC Tax clients.id. Loads the stored client and that '
                             'year of tax_returns.workflow_state instead of a JSON file.')
    parser.add_argument('--year', required=True, type=int, choices=list(SUPPORTED_YEARS),
                        help='Tax year (2023, 2024, or 2025).')
    parser.add_argument('--draft', action='store_true',
                        help='Load and report a draft client. Does not generate a '
                             'return packet, even when identity is complete.')
    parser.add_argument('--amend', action='store_true',
                        help='Produce a Form 1040-X amendment packet instead of a '
                             'full return. Requires --original.')
    parser.add_argument('--original', default=None,
                        help='Path to the originally-filed (as-filed) client config. '
                             'Required with --amend.')
    parser.add_argument('--state', default='federal', choices=['federal', 'IL'],
                        help='federal → Form 1040 packet (default). IL → original '
                             'Form IL-1040, or Form IL-1040-X when used with --amend.')
    parser.add_argument('--out', default='dist',
                        help='Output directory (default: dist)')
    parser.add_argument('--filename', default=None,
                        help='Output filename. Default: {client_id}_{year}_RETURN.pdf '
                             '(or {client_id}_{year}_1040X.pdf in --amend mode)')
    parser.add_argument('--birth-year', default=None,
                        help='Year of birth to print on Form IL-1040 for this generation.')
    parser.add_argument('--date-of-birth', default=None,
                        help='Full date of birth MM/DD/YYYY for the 2025 IL-1040. Not logged.')
    parser.add_argument('--digital-assets', default=None, choices=['yes', 'no'],
                        help='Stored answer for the Form 1040 digital-assets question.')
    parser.add_argument('--county', default=None,
                        help='Illinois county to print on Form IL-1040 for this generation.')
    parser.add_argument('--vehicle-method', default=None, choices=['actual', 'standard_mileage'],
                        help='Vehicle deduction method for this tax year.')
    parser.add_argument('--business-miles', default=None, type=int,
                        help='Business miles for the tax year.')
    parser.add_argument('--commuting-miles', default=None, type=int,
                        help='Commuting miles. Defaults to 0 under standard mileage.')
    parser.add_argument('--other-miles', default=None, type=int,
                        help='Other miles. Defaults to 0 under standard mileage.')
    parser.add_argument('--vehicle-placed-in-service', default=None,
                        help='Vehicle placed-in-service date MM/DD/YYYY. Left blank if omitted.')
    parser.add_argument('--made-payments-requiring-1099', default=None, choices=['yes', 'no'],
                        help='Schedule C line I. Left blank if omitted.')
    parser.add_argument('--filed-required-1099s', default=None, choices=['yes', 'no'],
                        help='Schedule C line J. Left blank if omitted or if line I is no.')
    parser.add_argument('--ssn-file', default=None,
                        help='Path outside the repository to a file containing the '
                             'full SSN for this generation only. The SSN is not logged.')
    args = parser.parse_args(argv)

    if args.amend and not args.original:
        parser.error("--amend requires --original (path to the as-filed config)")
    if args.draft and args.amend:
        parser.error("--draft cannot be combined with --amend")
    if not args.client and not args.client_id:
        parser.error("provide --client or --client-id")
    if args.client and args.client_id:
        parser.error("use only one of --client or --client-id")

    try:
        if args.client_id:
            cfg = load_stored_client(args.client_id, args.year)
        else:
            cfg = load_client(args.client)
    except ConfigError as e:
        print(f"Config error: {e}", file=sys.stderr)
        return 2
    except Exception as e:
        print(f"Config error: could not load stored client ({e.__class__.__name__})", file=sys.stderr)
        return 2

    if args.birth_year:
        cfg.setdefault('filer', {})['birth_year'] = str(args.birth_year)
    if args.date_of_birth:
        cfg.setdefault('filer', {})['date_of_birth'] = args.date_of_birth
        cfg['filer']['birth_year'] = args.date_of_birth[-4:]
    if args.digital_assets:
        cfg['digital_assets'] = args.digital_assets
    year_block = (cfg.get('years') or {}).get(args.year)
    if year_block is not None:
        sc = year_block.setdefault('schedule_c', {})
        if args.vehicle_method:
            sc['vehicle_method'] = args.vehicle_method
        if args.business_miles is not None:
            sc['business_miles'] = args.business_miles
        if args.commuting_miles is not None:
            sc['commuting_miles'] = args.commuting_miles
        if args.other_miles is not None:
            sc['other_miles'] = args.other_miles
        if args.vehicle_placed_in_service:
            sc['vehicle_placed_in_service'] = args.vehicle_placed_in_service
        top_sc = cfg.setdefault('schedule_c', {})
        if args.made_payments_requiring_1099:
            sc['made_payments_requiring_1099'] = args.made_payments_requiring_1099
            top_sc['made_payments_requiring_1099'] = args.made_payments_requiring_1099
            if args.made_payments_requiring_1099 == 'no':
                sc.pop('filed_required_1099s', None)
                top_sc.pop('filed_required_1099s', None)
        if args.filed_required_1099s and (args.made_payments_requiring_1099 or top_sc.get('made_payments_requiring_1099')) != 'no':
            sc['filed_required_1099s'] = args.filed_required_1099s
            top_sc['filed_required_1099s'] = args.filed_required_1099s
    if args.county:
        illinois = dict(cfg.get('illinois') or {})
        illinois['county'] = args.county
        cfg['illinois'] = illinois

    if not args.draft:
        try:
            cfg = apply_generation_ssn(cfg, args.ssn_file)
        except ConfigError as e:
            print(f"Config error: {e}", file=sys.stderr)
            return 2

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.draft:
        return _print_draft(cfg, args.year)

    if args.amend:
        try:
            original_cfg = load_client(args.original)
        except ConfigError as e:
            print(f"Config error (original): {e}", file=sys.stderr)
            return 2

        try:
            require_complete_identity(cfg)
            require_complete_identity(original_cfg)
        except ConfigError as e:
            print(f"Config error: {e}", file=sys.stderr)
            return 2

        form_label = 'IL-1040-X' if args.state == 'IL' else '1040-X'
        print(f"Amending ({form_label}): {cfg.get('display_name', cfg['client_id'])}")
        print(f"Filer: {cfg['filer']['first_name']} {cfg['filer']['last_name']}  "
              f"(filing status: {cfg['filer']['filing_status']})")
        print(f"Tax year: {args.year}")
        print(f"Original config: {args.original}")

        if args.state == 'IL':
            pdf_bytes = generate_il_amendment_packet(original_cfg, cfg, args.year)
            default_fname = f"{cfg['client_id']}_{args.year}_IL1040X.pdf"
        else:
            pdf_bytes = generate_amendment_packet(original_cfg, cfg, args.year)
            default_fname = f"{cfg['client_id']}_{args.year}_1040X.pdf"

        fname = args.filename or default_fname
        out_path = out_dir / fname
        out_path.write_bytes(pdf_bytes)
        print(f"\nWrote {out_path} ({len(pdf_bytes):,} bytes)")
        return 0

    print(f"Client: {cfg.get('display_name', cfg['client_id'])}")
    print(f"Filer: {cfg['filer']['first_name']} {cfg['filer']['last_name']}  "
          f"(filing status: {cfg['filer'].get('filing_status') or 'unknown'})")
    print(f"Tax year: {args.year}")

    if args.year not in PACKET_YEARS:
        print(
            f"Config error: tax year {args.year} has no packet filler or IRS "
            f"templates in this repo. Use --draft to load the client without "
            f"generating a return.",
            file=sys.stderr,
        )
        return 2

    try:
        require_complete_identity(cfg)
    except ConfigError as e:
        print(f"Config error: {e}", file=sys.stderr)
        return 2

    if args.state == 'IL':
        pdf_bytes = generate_il1040_packet(cfg, args.year)
        default_name = f"{cfg['client_id']}_{args.year}_IL1040.pdf"
    else:
        pdf_bytes = generate_packet(cfg, args.year)
        default_name = f"{cfg['client_id']}_{args.year}_RETURN.pdf"

    fname = args.filename or default_name
    out_path = out_dir / fname
    out_path.write_bytes(pdf_bytes)
    print(f"\nWrote {out_path} ({len(pdf_bytes):,} bytes)")
    return 0


def _print_draft(cfg, year):
    print(f"Draft client: {cfg.get('display_name', cfg['client_id'])}")
    print(f"Filer: {cfg['filer']['first_name']} {cfg['filer']['last_name']}")
    print(f"Tax year: {year}")
    if year not in cfg['years']:
        print(f"No year block for {year} in this config "
              f"(available: {sorted(cfg['years'])})")
    missing = missing_identity_fields(cfg)
    if missing:
        print("Identity still unknown (not invented):")
        for field in missing:
            print(f"  - {field}")
    else:
        print("Identity fields are present.")
    from .compute import compute_individual_return
    if year in cfg.get('years', {}) and (cfg.get('filer') or {}).get('filing_status'):
        qbi = compute_individual_return(cfg, year).get('f8995')
        if qbi:
            print("QBI deduction can be computed from Schedule C profit and half of SE tax.")
            print("Absent optional Form 8995 inputs treated as zero:")
            for fact in qbi.get('assumed_zero') or []:
                print(f"  - {fact}")
            print("Cooperative patronage is absent and treated as not a patron.")
        else:
            print("QBI deduction was not computed.")
    filer = cfg.get('filer') or {}
    if year == 2025 and not filer.get('date_of_birth'):
        print("Illinois full date of birth is not stored. Supply --date-of-birth to print it.")
    elif not filer.get('birth_year'):
        print("Illinois year of birth is not stored. Supply --birth-year to print it.")
    if not cfg.get('digital_assets'):
        print("Form 1040 digital-assets answer is not stored. The question stays blank.")
    if not ((cfg.get('illinois') or {}).get('county')):
        print("Illinois county is not stored. Supply --county to print it.")
    unallocated = cfg.get('_unallocated_expenses') or []
    if unallocated:
        print("Expenses left unallocated (no stored treatment to deduct them):")
        for category in unallocated:
            print(f"  - {category}")
    if year not in PACKET_YEARS:
        print(f"Packet generation is not available for {year}.")
    elif not identity_complete(cfg):
        print("Packet generation is blocked until identity is complete.")
        print("Supply the full SSN at generation time with --ssn-file or TAXGENERATOR_SSN.")
    else:
        print("Re-run without --draft to generate a packet for this year.")
    print("No return packet was written.")
    return 0


if __name__ == '__main__':
    sys.exit(main())
