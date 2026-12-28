"""Vehicle deduction helpers for Schedule C.

Actual costs remain the default. Standard mileage replaces those actual
vehicle costs; the two methods are never added together.
"""

STANDARD_MILEAGE_RATE = {
    2023: 0.655,
    2024: 0.67,
    2025: 0.70,
}

ACTUAL_VEHICLE_CATEGORIES = {
    'Car & Gas (Fuel)',
    'Vehicle Repairs, Oil & Tires',
    'Auto Insurance, Tolls & Parking',
}


def vehicle_config(source):
    """Read vehicle fields from a workflow_state or schedule_c dict."""
    source = source or {}
    nested = source.get('vehicle') if isinstance(source.get('vehicle'), dict) else {}
    method = source.get('vehicle_method') or nested.get('vehicle_method') or 'actual'
    miles = source.get('business_miles', nested.get('business_miles'))
    commuting = source.get('commuting_miles', nested.get('commuting_miles'))
    other = source.get('other_miles', nested.get('other_miles'))
    placed = source.get('vehicle_placed_in_service') or nested.get('vehicle_placed_in_service')
    return {
        'vehicle_method': method,
        'business_miles': None if miles is None or miles == '' else int(miles),
        'commuting_miles': commuting,
        'other_miles': other,
        'vehicle_placed_in_service': placed or None,
    }


def standard_mileage_amount(year, business_miles):
    rate = STANDARD_MILEAGE_RATE[int(year)]
    return int(round(int(business_miles) * rate))


def apply_standard_mileage(schedule_c, year):
    """Set Schedule C line 9 from business miles when that method is selected."""
    sc = schedule_c if schedule_c is not None else {}
    info = vehicle_config(sc)
    if info['vehicle_method'] != 'standard_mileage' or info['business_miles'] is None:
        return sc
    sc['vehicle_method'] = 'standard_mileage'
    sc['business_miles'] = info['business_miles']
    sc['commuting_miles'] = 0 if info['commuting_miles'] in (None, '') else int(info['commuting_miles'])
    sc['other_miles'] = 0 if info['other_miles'] in (None, '') else int(info['other_miles'])
    if info['vehicle_placed_in_service']:
        sc['vehicle_placed_in_service'] = info['vehicle_placed_in_service']
    sc['car_truck'] = standard_mileage_amount(year, info['business_miles'])
    return sc
