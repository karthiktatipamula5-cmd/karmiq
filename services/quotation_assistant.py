"""Transparent Python-based Smart Quotation Assistant for KARMIQ workers.

Calculates structured estimates strictly from worker-entered cost components
and real historical Quotation data stored in SQLite (no external AI APIs and
no hardcoded fake market prices).
"""

from decimal import Decimal
import re
from statistics import median

from .models import Quotation

# Minimum number of real non-withdrawn quotations required in the same
# profession category before showing a historical price range.
MIN_HISTORICAL_SAMPLES = 3

SCOPE_HINTS = [
    (
        ('wiring', 'rewiring', 'switchboard', 'mcb', 'panel', 'lighting', 'led', 'fan'),
        'Electrical materials (cables, switches, conduits) and safety testing labour.',
    ),
    (
        ('pipe', 'leak', 'plumbing', 'tap', 'sink', 'bathroom', 'drain', 'mixer'),
        'Plumbing fittings (pipes, valves, sealants) and leak-testing labour.',
    ),
    (
        ('cabinet', 'wardrobe', 'door', 'furniture', 'wood', 'plywood', 'shelf', 'modular'),
        'Wood/hardware materials (plywood, hinges, channels) and carpentry labour.',
    ),
    (
        ('paint', 'painting', 'repaint', 'wall', 'texture', 'waterproof', 'primer', 'putty'),
        'Paint/primer consumables, surface preparation, and application labour.',
    ),
    (
        ('ac', 'cooling', 'compressor', 'gas', 'duct', 'split', 'install', 'servicing'),
        'Servicing consumables/parts, diagnostics, and technician visit labour.',
    ),
    (
        ('interior', 'design', 'layout', 'planning', 'ceiling', 'decor', 'renovation'),
        'Concept planning, material specifications, site visits, and coordination.',
    ),
]


def _to_decimal(value):
    if value is None or value == '':
        return Decimal('0.00')
    return Decimal(str(value)).quantize(Decimal('0.01'))


def analyse_work_description(profession_label, work_description):
    """Build a concise work summary and cost-component hints from the description."""
    cleaned = ' '.join((work_description or '').split())
    lower = cleaned.lower()
    tokens = set(re.findall(r'[a-z0-9]+', lower))

    matched_hints = []
    for keywords, hint in SCOPE_HINTS:
        if any(kw in tokens or kw in lower for kw in keywords):
            matched_hints.append(hint)

    preview = cleaned[:220] + ('...' if len(cleaned) > 220 else '')
    if preview:
        work_summary = f'{profession_label} job: {preview}'
    else:
        work_summary = f'{profession_label} service request.'

    if not matched_hints:
        matched_hints = [
            f'Standard {profession_label.lower()} materials (if required), skilled labour, and travel/logistics.',
        ]

    return work_summary, matched_hints


def get_historical_price_range(service_category):
    """Return real historical price statistics only if sufficient DB data exists."""
    qs = Quotation.objects.filter(
        service_request__profession_required=service_category
    ).exclude(status=Quotation.Status.WITHDRAWN)

    prices = [float(p) for p in qs.values_list('estimated_total_price', flat=True)]
    days_list = [int(d) for d in qs.values_list('expected_completion_days', flat=True)]
    count = len(prices)

    if count < MIN_HISTORICAL_SAMPLES:
        return {
            'sufficient_data': False,
            'sample_count': count,
            'min_required': MIN_HISTORICAL_SAMPLES,
            'explanation': (
                f'Historical pricing data is insufficient for this category '
                f'({count} quotation{"s" if count != 1 else ""} found; at least '
                f'{MIN_HISTORICAL_SAMPLES} required). This estimate is based solely '
                f'on the costs you entered.'
            ),
        }

    min_price = Decimal(str(round(min(prices), 2)))
    max_price = Decimal(str(round(max(prices), 2)))
    avg_price = Decimal(str(round(sum(prices) / count, 2)))
    median_price = Decimal(str(round(median(prices), 2)))
    avg_days = round(sum(days_list) / len(days_list), 1) if days_list else None

    return {
        'sufficient_data': True,
        'sample_count': count,
        'min_price': min_price,
        'max_price': max_price,
        'avg_price': avg_price,
        'median_price': median_price,
        'avg_days': avg_days,
        'explanation': (
            f'Based on {count} real non-withdrawn quotations submitted in this '
            f'category on KARMIQ (range ₹{min_price:.2f}–₹{max_price:.2f}, '
            f'median ₹{median_price:.2f}).'
        ),
    }


def calculate_quotation_estimate(
    service_request,
    material_cost,
    labour_cost,
    transportation_cost,
    other_expenses,
    expected_completion_days,
    work_description='',
):
    """Calculate the full transparent cost breakdown and draft quotation payload."""
    material = _to_decimal(material_cost)
    labour = _to_decimal(labour_cost)
    transport = _to_decimal(transportation_cost)
    other = _to_decimal(other_expenses)
    total = (material + labour + transport + other).quantize(Decimal('0.01'))

    def _share(amount):
        if total <= 0:
            return 0.0
        return round(float((amount / total) * Decimal('100')), 1)

    profession_label = service_request.get_profession_required_display()
    description_used = (work_description or service_request.description).strip()
    work_summary, scope_hints = analyse_work_description(profession_label, description_used)
    historical = get_historical_price_range(service_request.profession_required)

    cost_breakdown = [
        {'label': 'Material Cost', 'amount': material, 'share': _share(material)},
        {'label': 'Labour Cost', 'amount': labour, 'share': _share(labour)},
        {'label': 'Transportation Cost', 'amount': transport, 'share': _share(transport)},
        {'label': 'Other Expenses', 'amount': other, 'share': _share(other)},
    ]

    calculation_explanation = (
        f'₹{material:.2f} (Materials) + ₹{labour:.2f} (Labour) + '
        f'₹{transport:.2f} (Transportation) + ₹{other:.2f} (Other Expenses) '
        f'= ₹{total:.2f} Estimated Total.'
    )

    assumptions = [
        'Estimate is based strictly on the costs you entered and the customer\'s written description.',
        'Does not include unforeseen hidden repairs, structural changes, or extra client-requested scope.',
        'Review and adjust all figures before submitting — quotations are never sent automatically.',
    ]
    if not historical['sufficient_data']:
        assumptions.insert(
            1,
            'No market price range is shown because fewer than 3 real quotations exist in this category.',
        )
    else:
        assumptions.insert(
            1,
            'Historical price range reflects past KARMIQ quotations only and may vary by job size or materials.',
        )

    # Draft proposal text ready to review/edit in the existing QuotationForm.
    draft_proposal = (
        f'Estimated scope for {service_request.title}: {scope_hints[0]} '
        f'Expected completion in {expected_completion_days} '
        f'day{"s" if expected_completion_days != 1 else ""}. '
        f'All figures are reviewed and confirmed by me prior to submission.'
    )

    extra_lines = []
    if transport > 0:
        extra_lines.append(f'Transportation: ₹{transport:.2f}')
    if other > 0:
        extra_lines.append(f'Other expenses: ₹{other:.2f}')
    draft_notes = ' | '.join(extra_lines)

    return {
        'work_summary': work_summary,
        'scope_hints': scope_hints,
        'cost_breakdown': cost_breakdown,
        'material_cost': material,
        'labour_cost': labour,
        'transportation_cost': transport,
        'other_expenses': other,
        'estimated_total': total,
        'expected_completion_days': expected_completion_days,
        'historical_range': historical,
        'calculation_explanation': calculation_explanation,
        'assumptions': assumptions,
        'draft_proposal': draft_proposal,
        'draft_notes': draft_notes,
    }
