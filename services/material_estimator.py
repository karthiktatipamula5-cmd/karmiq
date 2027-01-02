"""Configurable, deterministic Smart Material Estimator for KARMIQ workers.

Pure Python calculation functions — NOT a trained ML model and contains
NO hardcoded market prices. Workers enter their own unit prices and review
all assumptions before transferring material costs to the Quotation Assistant.
"""

from decimal import Decimal
import math

# Central configurable assumptions (kept out of views/templates).
ESTIMATOR_CONFIG = {
    'painting': {
        'door_area_sqft': 21.0,
        'window_area_sqft': 15.0,
        'default_coverage_sqft_per_litre': 110.0,
        'primer_coverage_sqft_per_litre': 120.0,
        'default_wastage_pct': 10.0,
    },
    'flooring': {
        'default_wastage_pct': 10.0,
        'adhesive_kg_per_sqft': 0.25,
        'grout_kg_per_sqft': 0.05,
        'tile_sizes': {
            '12x12': {'label': '12 × 12 in (1.0 sq ft)', 'area_sqft': 1.0},
            '18x18': {'label': '18 × 18 in (2.25 sq ft)', 'area_sqft': 2.25},
            '24x24': {'label': '24 × 24 in / 2 × 2 ft (4.0 sq ft)', 'area_sqft': 4.0},
            '24x48': {'label': '24 × 48 in / 2 × 4 ft (8.0 sq ft)', 'area_sqft': 8.0},
        },
    },
    'electrical': {
        'wire_per_light_point_m': 5.0,
        'wire_per_fan_point_m': 6.0,
        'conduit_factor': 0.9,
        'junction_box_points_ratio': 0.25,
    },
    'plumbing': {
        'pipe_per_bathroom_m': 8.0,
        'elbows_per_tap': 2,
        'elbows_per_bathroom': 4,
        'valves_per_bathroom': 2,
        'sealant_per_bathroom': 1,
    },
}

SERVICE_ESTIMATOR_CHOICES = [
    ('painting', 'Painting'),
    ('flooring', 'Flooring & Tiling'),
    ('electrical', 'Electrical Work'),
    ('plumbing', 'Plumbing'),
]


def _make_item(key, name, quantity, unit, wastage_allowance='—', unit_price=Decimal('0.00')):
    qty_dec = Decimal(str(round(float(quantity), 2))).quantize(Decimal('0.01'))
    price_dec = Decimal(str(unit_price)).quantize(Decimal('0.01'))
    total_dec = (qty_dec * price_dec).quantize(Decimal('0.01'))
    return {
        'key': key,
        'name': name,
        'quantity': qty_dec,
        'unit': unit,
        'wastage_allowance': wastage_allowance,
        'unit_price': price_dec,
        'total_cost': total_dec,
    }


def estimate_painting_materials(
    room_length,
    room_width,
    wall_height,
    num_doors=0,
    num_windows=0,
    num_coats=2,
    coverage_rate=None,
    wastage_pct=None,
):
    """Calculate paint & primer quantities for four walls minus openings."""
    cfg = ESTIMATOR_CONFIG['painting']
    length = float(room_length)
    width = float(room_width)
    height = float(wall_height)
    doors = int(num_doors)
    windows = int(num_windows)
    coats = int(num_coats)
    coverage = float(coverage_rate if coverage_rate is not None else cfg['default_coverage_sqft_per_litre'])
    wastage = float(wastage_pct if wastage_pct is not None else cfg['default_wastage_pct'])

    gross_wall_area = 2.0 * (length + width) * height
    openings_area = (doors * cfg['door_area_sqft']) + (windows * cfg['window_area_sqft'])
    net_wall_area = max(0.0, gross_wall_area - openings_area)
    total_paintable_area = net_wall_area * coats

    wastage_multiplier = 1.0 + (wastage / 100.0)
    raw_paint_litres = total_paintable_area / coverage if coverage > 0 else 0.0
    total_paint_litres = round(raw_paint_litres * wastage_multiplier, 2)
    paint_wastage_l = round(total_paint_litres - raw_paint_litres, 2)

    raw_primer_litres = net_wall_area / cfg['primer_coverage_sqft_per_litre']
    total_primer_litres = round(raw_primer_litres * wastage_multiplier, 2)
    primer_wastage_l = round(total_primer_litres - raw_primer_litres, 2)

    items = [
        _make_item(
            'interior_paint',
            f'Wall Paint ({coats} coat{"s" if coats != 1 else ""})',
            total_paint_litres,
            'litres',
            f'+{wastage:.0f}% (~{paint_wastage_l:.2f} L)',
        ),
        _make_item(
            'wall_primer',
            'Wall Primer (1 coat)',
            total_primer_litres,
            'litres',
            f'+{wastage:.0f}% (~{primer_wastage_l:.2f} L)',
        ),
    ]

    return {
        'category': 'painting',
        'category_label': 'Painting',
        'is_rough_estimate': False,
        'summary_metrics': [
            {'label': 'Gross Wall Area', 'value': f'{gross_wall_area:.1f} sq ft'},
            {'label': 'Doors & Windows Deducted', 'value': f'{openings_area:.1f} sq ft'},
            {'label': 'Net Wall Area', 'value': f'{net_wall_area:.1f} sq ft'},
            {'label': f'Total Coat Area (×{coats})', 'value': f'{total_paintable_area:.1f} sq ft'},
        ],
        'items': items,
        'total_material_cost': sum((item['total_cost'] for item in items), Decimal('0.00')),
        'assumptions': [
            f'Wall area formula: 2 × (length + width) × height in feet.',
            f'Deducts {cfg["door_area_sqft"]:.0f} sq ft per door and {cfg["window_area_sqft"]:.0f} sq ft per window.',
            f'Paint coverage rate used: {coverage:.0f} sq ft/litre per coat; primer coverage: {cfg["primer_coverage_sqft_per_litre"]:.0f} sq ft/litre.',
            f'Includes {wastage:.0f}% wastage allowance. Ceiling painting is not included.',
            'No market prices are assumed — enter your local unit prices to calculate cost.',
        ],
    }


def estimate_flooring_materials(floor_length, floor_width, tile_size_key='24x24', wastage_pct=None):
    """Calculate tile count (including wastage), adhesive, and grout estimates."""
    cfg = ESTIMATOR_CONFIG['flooring']
    length = float(floor_length)
    width = float(floor_width)
    tile_info = cfg['tile_sizes'][tile_size_key]
    tile_area = float(tile_info['area_sqft'])
    wastage = float(wastage_pct if wastage_pct is not None else cfg['default_wastage_pct'])

    floor_area = length * width
    area_with_wastage = floor_area * (1.0 + wastage / 100.0)
    base_tiles = math.ceil(floor_area / tile_area) if floor_area > 0 else 0
    total_tiles = math.ceil(area_with_wastage / tile_area) if floor_area > 0 else 0
    wastage_tiles = max(0, total_tiles - base_tiles)

    adhesive_kg = round(area_with_wastage * cfg['adhesive_kg_per_sqft'], 2)
    grout_kg = round(area_with_wastage * cfg['grout_kg_per_sqft'], 2)

    items = [
        _make_item(
            'tiles',
            f'Floor Tiles — {tile_info["label"]}',
            total_tiles,
            'tiles',
            f'+{wastage:.0f}% (+{wastage_tiles} tiles)',
        ),
        _make_item(
            'tile_adhesive',
            'Tile Adhesive',
            adhesive_kg,
            'kg',
            f'Included in {wastage:.0f}% area allowance',
        ),
        _make_item(
            'tile_grout',
            'Tile Grout',
            grout_kg,
            'kg',
            f'Included in {wastage:.0f}% area allowance',
        ),
    ]

    return {
        'category': 'flooring',
        'category_label': 'Flooring & Tiling',
        'is_rough_estimate': False,
        'summary_metrics': [
            {'label': 'Net Floor Area', 'value': f'{floor_area:.1f} sq ft'},
            {'label': 'Area with Wastage', 'value': f'{area_with_wastage:.1f} sq ft'},
            {'label': 'Base Tiles Needed', 'value': f'{base_tiles} tiles'},
            {'label': 'Wastage Allowance', 'value': f'+{wastage_tiles} tiles ({wastage:.0f}%)'},
        ],
        'items': items,
        'total_material_cost': sum((item['total_cost'] for item in items), Decimal('0.00')),
        'assumptions': [
            f'Selected tile size: {tile_info["label"]}.',
            f'Includes {wastage:.0f}% wastage allowance rounded up to whole tiles.',
            f'Rough consumable allowances: {cfg["adhesive_kg_per_sqft"]} kg adhesive/sq ft and {cfg["grout_kg_per_sqft"]} kg grout/sq ft.',
            'Enter your local unit prices below to calculate the approximate material total.',
        ],
    }


def estimate_electrical_materials(num_lights=0, num_fans=0, num_switches=0, wiring_distance_m=0):
    """Calculate a rough electrical material checklist (site inspection required)."""
    cfg = ESTIMATOR_CONFIG['electrical']
    lights = int(num_lights)
    fans = int(num_fans)
    switches = int(num_switches)
    distance = float(wiring_distance_m)

    total_wire_m = round(
        distance + (lights * cfg['wire_per_light_point_m']) + (fans * cfg['wire_per_fan_point_m']),
        2,
    )
    conduit_m = round(total_wire_m * cfg['conduit_factor'], 2)
    points_total = lights + fans + switches
    junction_boxes = max(1, math.ceil(points_total * cfg['junction_box_points_ratio'])) if points_total else 0

    items = [
        _make_item('wiring_cable', 'Copper Wiring Cable (rough)', total_wire_m, 'metres', 'Approx. routing allowance'),
        _make_item('conduit_pipe', 'PVC Conduit Pipe (rough)', conduit_m, 'metres', '90% of cable run'),
        _make_item('switches_modules', 'Switches / Modules', switches, 'units', 'As entered'),
        _make_item('light_holders', 'Light Holders / Points', lights, 'units', 'As entered'),
        _make_item('fan_fittings', 'Fan Box / Regulator Sets', fans, 'sets', 'As entered'),
        _make_item('junction_boxes', 'Junction / Modular Boxes (rough)', junction_boxes, 'units', '1 per ~4 points'),
    ]

    return {
        'category': 'electrical',
        'category_label': 'Electrical Work',
        'is_rough_estimate': True,
        'summary_metrics': [
            {'label': 'Total Points', 'value': f'{points_total} points'},
            {'label': 'Est. Wire Length', 'value': f'{total_wire_m:.1f} m'},
            {'label': 'Est. Conduit Pipe', 'value': f'{conduit_m:.1f} m'},
            {'label': 'Junction Boxes', 'value': f'{junction_boxes} boxes'},
        ],
        'items': items,
        'total_material_cost': sum((item['total_cost'] for item in items), Decimal('0.00')),
        'assumptions': [
            'Rough estimate only — actual wire gauge, MCBs, earthing, and routing require an on-site inspection.',
            f'Wire allowance adds {cfg["wire_per_light_point_m"]:.0f} m per light point and {cfg["wire_per_fan_point_m"]:.0f} m per fan point to your wiring distance.',
            'Distribution board/MCB pricing and circuit load calculations are not included.',
            'Enter your local unit prices below to compute the approximate material cost.',
        ],
    }


def estimate_plumbing_materials(num_taps=0, num_bathrooms=0, pipe_length_m=0, other_fittings=0):
    """Calculate a rough plumbing material checklist (site inspection required)."""
    cfg = ESTIMATOR_CONFIG['plumbing']
    taps = int(num_taps)
    bathrooms = int(num_bathrooms)
    pipe_len = float(pipe_length_m)
    other = int(other_fittings)

    total_pipe_m = round(pipe_len + (bathrooms * cfg['pipe_per_bathroom_m']), 2)
    elbows = (taps * cfg['elbows_per_tap']) + (bathrooms * cfg['elbows_per_bathroom']) + other
    valves = max(1, bathrooms * cfg['valves_per_bathroom']) if (bathrooms or taps) else 0
    sealant_packs = max(1, bathrooms * cfg['sealant_per_bathroom']) if (bathrooms or taps or other) else 0

    items = [
        _make_item('plumbing_pipe', 'CPVC / PVC Pipe (rough)', total_pipe_m, 'metres', f'+{cfg["pipe_per_bathroom_m"]:.0f} m/bathroom'),
        _make_item('taps', 'Taps / Faucets', taps, 'units', 'As entered'),
        _make_item('elbows_connectors', 'Elbows, Tees & Connectors (rough)', elbows, 'units', 'Est. routing joints'),
        _make_item('isolation_valves', 'Angle / Isolation Valves (rough)', valves, 'units', 'Est. shut-off points'),
        _make_item('sealant_consumables', 'Teflon Tape & Solvent Cement (rough)', sealant_packs, 'sets', 'Joint sealing'),
    ]
    if other:
        items.append(
            _make_item('other_fittings', 'Other Fittings', other, 'units', 'As entered')
        )

    return {
        'category': 'plumbing',
        'category_label': 'Plumbing',
        'is_rough_estimate': True,
        'summary_metrics': [
            {'label': 'Est. Pipe Length', 'value': f'{total_pipe_m:.1f} m'},
            {'label': 'Taps & Fixtures', 'value': f'{taps + other} units'},
            {'label': 'Est. Connectors', 'value': f'{elbows} units'},
            {'label': 'Est. Valves', 'value': f'{valves} units'},
        ],
        'items': items,
        'total_material_cost': sum((item['total_cost'] for item in items), Decimal('0.00')),
        'assumptions': [
            'Rough estimate only — actual pipe diameters, concealed wall lines, and drainage require a site inspection.',
            f'Adds {cfg["pipe_per_bathroom_m"]:.0f} m of pipe per bathroom to your approximate pipe length.',
            'Sanitaryware (sinks, WC, showers) and waterproofing are not included automatically.',
            'Enter your local unit prices below to compute the approximate material cost.',
        ],
    }
