from django.shortcuts import render

# Starter category data for the MVP homepage.
# In a later phase, this can be moved into a database model.
SERVICE_CATEGORIES = [
    {
        'name': 'Electricians',
        'icon': 'bi-lightning-charge',
        'description': 'Wiring, lighting installations, switchboard repairs, and safety checks.',
        'accent': 'blue',
    },
    {
        'name': 'Plumbers',
        'icon': 'bi-droplet',
        'description': 'Pipe fitting, leak repairs, tap replacements, and bathroom fixtures.',
        'accent': 'teal',
    },
    {
        'name': 'Carpenters',
        'icon': 'bi-hammer',
        'description': 'Furniture making, repairs, doors, shelves, and custom woodwork.',
        'accent': 'amber',
    },
    {
        'name': 'Painters',
        'icon': 'bi-brush',
        'description': 'Interior and exterior painting, wall finishing, and clean repainting.',
        'accent': 'indigo',
    },
    {
        'name': 'AC Technicians',
        'icon': 'bi-snow',
        'description': 'AC installation, regular servicing, cooling issues, and gas refilling.',
        'accent': 'cyan',
    },
    {
        'name': 'Interior Designers',
        'icon': 'bi-palette',
        'description': 'Space planning, modern layouts, lighting concepts, and room styling.',
        'accent': 'slate',
    },
]

HOW_IT_WORKS_STEPS = [
    {
        'number': '01',
        'icon': 'bi-grid',
        'title': 'Choose a Service',
        'description': 'Select the trade you need—from quick electrical fixes to full interior design.',
    },
    {
        'number': '02',
        'icon': 'bi-person-check',
        'title': 'Find Skilled Workers',
        'description': 'Browse skilled professionals by trade and pick the right match for your job.',
    },
    {
        'number': '03',
        'icon': 'bi-check2-circle',
        'title': 'Get the Work Done',
        'description': 'Connect directly, agree on details, and complete your work smoothly.',
    },
]


def home(request):
    """Render the main KARMIQ homepage."""
    context = {
        'service_categories': SERVICE_CATEGORIES,
        'how_it_works_steps': HOW_IT_WORKS_STEPS,
    }
    return render(request, 'services/home.html', context)
