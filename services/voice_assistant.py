"""Deterministic Telugu and English Voice Assistant intent engine for KARMIQ.

Pure Python rule-based parser — NO external AI APIs, NO audio storage, and
strictly limited to safe navigation, search, summary, and draft-confirmation
intents. Never accepts quotations, makes payments, or modifies account data.
"""

import re
from urllib.parse import urlencode

from django.urls import reverse

from accounts.models import UserProfile
from workers.models import WorkerProfile

from .models import Project, Quotation, ServiceRequest

SUPPORTED_LANGUAGES = ('en-IN', 'te-IN')
DEFAULT_LANGUAGE = 'en-IN'
MAX_COMMAND_LENGTH = 400

PROFESSION_LABELS_EN = dict(WorkerProfile.Profession.choices)
PROFESSION_LABELS_TE = {
    WorkerProfile.Profession.ELECTRICIAN: 'ఎలక్ట్రీషియన్',
    WorkerProfile.Profession.PLUMBER: 'ప్లంబర్',
    WorkerProfile.Profession.CARPENTER: 'కార్పెంటర్',
    WorkerProfile.Profession.PAINTER: 'పెయింటర్',
    WorkerProfile.Profession.AC_TECHNICIAN: 'ఏసీ టెక్నీషియన్',
    WorkerProfile.Profession.INTERIOR_DESIGNER: 'ఇంటీరియర్ డిజైనర్',
    WorkerProfile.Profession.OTHER: 'ఇతర కార్మికులు',
}

# Profession keyword mapping across English, Telugu script, and romanized Telugu.
PROFESSION_KEYWORDS = [
    (WorkerProfile.Profession.ELECTRICIAN, (
        'electrician', 'electric', 'wiring', 'switchboard', 'short circuit',
        'ఎలక్ట్రీషియన్', 'ఎలెక్ట్రీషియన్', 'కరెంట్', 'వైరింగ్', 'విద్యుత్',
        'elekrisiyan', 'current pani',
    )),
    (WorkerProfile.Profession.PLUMBER, (
        'plumber', 'plumbing', 'pipe', 'leak', 'leakage', 'tap', 'faucet', 'drain',
        'ప్లంబర్', 'ప్లంబింగ్', 'పైప్', 'లీక్', 'నల్లా', 'నీళ్ల పైప్',
        'plambar',
    )),
    (WorkerProfile.Profession.CARPENTER, (
        'carpenter', 'carpentry', 'woodwork', 'furniture', 'cabinet', 'door repair',
        'కార్పెంటర్', 'వడ్రంగి', 'ఫర్నిచర్', 'చెక్క', 'తలుపు',
        'vadrangi',
    )),
    (WorkerProfile.Profession.PAINTER, (
        'painter', 'painting', 'paint', 'whitewash', 'wall paint', 'repaint',
        'పెయింటర్', 'పెయింటింగ్', 'పెయింట్', 'రంగు', 'గోడలకు రంగు',
        'peintar', 'rangu',
    )),
    (WorkerProfile.Profession.AC_TECHNICIAN, (
        'ac technician', 'ac repair', 'ac service', 'air conditioner', 'hvac', 'cooling',
        'gas refill', 'ac ',
        'ఏసీ', 'ఏసి', 'ఎసి', 'ఎయిర్ కండీషనర్', 'ఏసీ టెక్నీషియన్', 'ఏసీ రిపేర్',
        'acmechanic',
    )),
    (WorkerProfile.Profession.INTERIOR_DESIGNER, (
        'interior designer', 'interior design', 'interior', 'room design', 'home decor',
        'ఇంటీరియర్', 'ఇంటీరియర్ డిజైనర్', 'రూమ్ డిజైన్',
    )),
]

# Unsafe / disallowed actions that voice commands must NEVER execute.
BLOCKED_KEYWORDS = (
    'accept quotation', 'accept quote', 'approve quotation', 'approve quote',
    'accept the quote', 'accept the quotation', 'auto accept',
    'reject quotation', 'reject quote',
    'make payment', 'pay now', 'pay worker', 'send money', 'transfer money', 'payment',
    'change password', 'change my password', 'reset password', 'reset my password',
    'password', 'change email', 'change my email', 'delete account', 'delete my account',
    'కొటేషన్ యాక్సెప్ట్', 'కొటేషన్ ఆమోదించు', 'యాక్సెప్ట్ చేయ', 'ఆమోదించు',
    'పేమెంట్', 'డబ్బు చెల్లించు', 'చెల్లింపు',
    'పాస్‌వర్డ్', 'పాస్వర్డ్', 'ఇమెయిల్ మార్చు', 'అకౌంట్ డిలీట్', 'ఖాతా తొలగించు',
)

# Intent keywords across English, Telugu script, and romanized Telugu.
QUOTATION_KEYWORDS = (
    'quotation', 'quotations', 'quote', 'quotes', 'bid', 'bids', 'estimate',
    'కొటేషన్', 'కొటేషన్స్', 'కొటేషన్లు', 'కోట్', 'ధర', 'అంచనా',
)
PROJECT_KEYWORDS = (
    'project', 'projects', 'active project', 'my work', 'work status', 'progress',
    'ప్రాజెక్ట్', 'ప్రాజెక్టు', 'ప్రాజెక్ట్స్', 'ప్రాజెక్టులు', 'పని స్థితి', 'నా పనులు',
)
DASHBOARD_KEYWORDS = (
    'dashboard', 'my account', 'home page', 'profile', 'my page',
    'డాష్‌బోర్డ్', 'డాష్బోర్డ్', 'నా ఖాతా', 'ప్రొఫైల్',
)
HELP_KEYWORDS = (
    'help', 'what can you do', 'commands', 'how to use', 'guide',
    'సహాయం', 'హెల్ప్', 'ఎలా వాడాలి', 'కమాండ్లు',
)
CREATE_REQUEST_KEYWORDS = (
    'create request', 'create a request', 'new request', 'post request', 'post a request',
    'service request', 'book a ', 'book an ', 'hire a ', 'hire an ', 'raise a request',
    'submit request', 'start a request', 'need to post', 'want to post',
    'రిక్వెస్ట్ క్రియేట్', 'రిక్వెస్ట్ పెట్టు', 'కొత్త రిక్వెస్ట్', 'సేవ అభ్యర్థన',
    'బుక్ చేయ', 'పని పెట్టాలి', 'రిక్వెస్ట్ పెట్టాలి',
)
AVAILABLE_JOBS_KEYWORDS = (
    'available job', 'available jobs', 'new request', 'new requests', 'open job', 'open jobs',
    'customer request', 'customer requests', 'work request', 'jobs for me', 'find job', 'find jobs',
    'కొత్త పనులు', 'అందుబాటులో ఉన్న పనులు', 'జాబ్స్', 'ఉద్యోగాలు', 'కస్టమర్ రిక్వెస్ట్',
)
FIND_WORKER_KEYWORDS = (
    'find', 'search', 'looking for', 'near me', 'show workers', 'need a', 'need an',
    'want a', 'want an', 'get a', 'get an',
    'కావాలి', 'చూపించు', 'వెతుకు', 'దగ్గరలో', 'కనుగొను', 'కార్మికులు',
    'kavali', 'chupinchu', 'vetuku',
)

# Very light deterministic city extraction for "in <City>" or Telugu "<City>లో".
CITY_PATTERN_EN = re.compile(r'\bin\s+([A-Za-z][A-Za-z\s]{1,28})$', re.IGNORECASE)
KNOWN_CITIES = {
    'hyderabad': 'Hyderabad',
    'bengaluru': 'Bengaluru',
    'bangalore': 'Bengaluru',
    'chennai': 'Chennai',
    'mumbai': 'Mumbai',
    'delhi': 'Delhi',
    'pune': 'Pune',
    'visakhapatnam': 'Visakhapatnam',
    'vizag': 'Visakhapatnam',
    'vijayawada': 'Vijayawada',
    'warangal': 'Warangal',
    'tirupati': 'Tirupati',
    'guntur': 'Guntur',
    'హైదరాబాద్': 'Hyderabad',
    'బెంగళూరు': 'Bengaluru',
    'చెన్నై': 'Chennai',
    'విశాఖపట్నం': 'Visakhapatnam',
    'విజయవాడ': 'Vijayawada',
    'వరంగల్': 'Warangal',
    'తిరుపతి': 'Tirupati',
    'గుంటూరు': 'Guntur',
}


def normalize_language(raw_lang):
    lang = (raw_lang or '').strip()
    if lang in SUPPORTED_LANGUAGES:
        return lang
    if lang.lower().startswith('te'):
        return 'te-IN'
    return DEFAULT_LANGUAGE


def _has_any(text_lower, keywords):
    return any(kw in text_lower for kw in keywords)


def _extract_profession(text_lower):
    padded = f' {text_lower} '
    for profession_key, keywords in PROFESSION_KEYWORDS:
        if any(kw in padded for kw in keywords):
            return profession_key
    return ''


def _extract_city(raw_text):
    lower = raw_text.lower()
    for token, canonical in KNOWN_CITIES.items():
        if token in lower:
            return canonical
    # Fallback only for clear trailing English "in <CityName>" (avoid generic words).
    match = CITY_PATTERN_EN.search(raw_text.strip(' .?!'))
    if match:
        candidate = ' '.join(match.group(1).split())
        stop_words = {'my', 'the', 'this', 'area', 'karmiq', 'english', 'telugu', 'app', 'near'}
        first_word = candidate.split()[0].lower()
        if first_word not in stop_words and len(candidate) <= 25:
            return candidate.title()
    return ''


def _get_role(user):
    if user is None or not user.is_authenticated:
        return 'guest'
    profile = getattr(user, 'profile', None)
    if profile is None:
        return 'guest'
    if profile.is_worker:
        return 'worker'
    if profile.is_customer:
        return 'customer'
    return 'guest'


def _suggestions_for(role, lang):
    if lang == 'te-IN':
        if role == 'worker':
            return [
                'కొత్త పనులు చూపించు',
                'నా quotation చూపించు',
                'నా ప్రాజెక్టులు చూపించు',
                'డాష్‌బోర్డ్ ఓపెన్ చేయి',
            ]
        return [
            'నాకు ఒక ప్లంబర్ కావాలి',
            'నాకు పెయింటర్ కావాలి',
            'నా quotation చూపించు',
            'నా ప్రాజెక్టులు చూపించు',
        ]
    if role == 'worker':
        return [
            'Show available jobs',
            'Show my quotations',
            'Show my active projects',
            'Open my dashboard',
        ]
    return [
        'Find an electrician near me',
        'I need a plumber in Hyderabad',
        'Create a service request for a painter',
        'Show my active projects',
    ]


def interpret_voice_command(text, language=DEFAULT_LANGUAGE, user=None):
    """Interpret a Telugu or English text command safely with role-aware responses."""
    lang = normalize_language(language)
    is_te = lang == 'te-IN'
    cleaned = ' '.join((text or '').split())[:MAX_COMMAND_LENGTH]
    lower = cleaned.lower()
    role = _get_role(user)

    base = {
        'ok': True,
        'language': lang,
        'input_text': cleaned,
        'intent': 'unknown',
        'reply_text': '',
        'speak_text': '',
        'requires_confirmation': False,
        'is_blocked': False,
        'action_url': '',
        'action_label': '',
        'extracted': {},
        'summary_items': [],
        'suggestions': _suggestions_for(role, lang),
    }

    if not cleaned:
        base['ok'] = False
        base['reply_text'] = (
            'దయచేసి ఒక కమాండ్ చెప్పండి లేదా టైప్ చేయండి.'
            if is_te else
            'Please speak or type a command first.'
        )
        base['speak_text'] = base['reply_text']
        return base

    # 1. Safety guard: block sensitive actions over voice commands.
    if _has_any(lower, BLOCKED_KEYWORDS):
        base['intent'] = 'blocked_action'
        base['is_blocked'] = True
        if is_te:
            base['reply_text'] = (
                'భద్రత కోసం వాయిస్ కమాండ్ ద్వారా కొటేషన్ ఆమోదించడం, పేమెంట్ చేయడం '
                'లేదా ఖాతా వివరాలు మార్చడం సాధ్యం కాదు. దయచేసి సంబంధిత పేజీని ఉపయోగించండి.'
            )
        else:
            base['reply_text'] = (
                'For your safety, voice commands cannot accept or reject quotations, '
                'make payments, or change account settings. Please use the secure page buttons directly.'
            )
        base['speak_text'] = base['reply_text']
        return base

    profession = _extract_profession(lower)
    city = _extract_city(cleaned)

    # 2. Help intent
    if _has_any(lower, HELP_KEYWORDS):
        base['intent'] = 'help'
        if is_te:
            base['reply_text'] = (
                'మీరు కార్మికులను వెతకడం, కొత్త సర్వీస్ రిక్వెస్ట్ ప్రారంభించడం, '
                'కొటేషన్లు చూడటం, ప్రాజెక్ట్ స్థితిని తనిఖీ చేయడం మరియు డాష్‌బోర్డ్‌కు వెళ్లడం చేయవచ్చు.'
            )
        else:
            base['reply_text'] = (
                'I can help you find workers, start a service request (with your confirmation), '
                'check quotations, view active projects, browse available jobs, or open your dashboard.'
            )
        base['speak_text'] = base['reply_text']
        return base

    # 3. Quotations intent (strictly scoped to request.user!)
    if _has_any(lower, QUOTATION_KEYWORDS):
        base['intent'] = 'view_quotations'
        if role == 'guest':
            base['action_url'] = reverse('accounts:login')
            base['action_label'] = 'లాగిన్ అవ్వండి' if is_te else 'Login to View Quotations'
            base['reply_text'] = (
                'మీ కొటేషన్లు చూడటానికి దయచేసి ముందుగా లాగిన్ అవ్వండి.'
                if is_te else
                'Please log in to view your quotations securely.'
            )
        elif role == 'worker':
            qs = Quotation.objects.filter(worker=user)
            total = qs.count()
            pending = qs.filter(status=Quotation.Status.PENDING).count()
            accepted = qs.filter(status=Quotation.Status.ACCEPTED).count()
            base['action_url'] = reverse('services:my_quotations')
            base['action_label'] = 'నా కొటేషన్లు తెరవండి' if is_te else 'Open My Quotations'
            base['summary_items'] = [
                {'label': 'మొత్తం' if is_te else 'Total', 'value': total},
                {'label': 'పెండింగ్' if is_te else 'Pending', 'value': pending},
                {'label': 'ఆమోదించబడినవి' if is_te else 'Accepted', 'value': accepted},
            ]
            base['reply_text'] = (
                f'మీకు మొత్తం {total} కొటేషన్లు ఉన్నాయి. పెండింగ్: {pending}, ఆమోదించబడినవి: {accepted}.'
                if is_te else
                f'You have {total} quotation{"s" if total != 1 else ""}: {pending} pending and {accepted} accepted.'
            )
        else:
            qs = Quotation.objects.filter(service_request__customer=user).exclude(
                status=Quotation.Status.WITHDRAWN
            )
            total = qs.count()
            pending = qs.filter(status=Quotation.Status.PENDING).count()
            base['action_url'] = reverse('accounts:customer_dashboard') + '#received-quotations'
            base['action_label'] = 'అందిన కొటేషన్లు చూడండి' if is_te else 'View Received Quotations'
            base['summary_items'] = [
                {'label': 'మొత్తం' if is_te else 'Received', 'value': total},
                {'label': 'పెండింగ్' if is_te else 'Pending', 'value': pending},
            ]
            base['reply_text'] = (
                f'మీ రిక్వెస్ట్‌లకు {total} కొటేషన్లు అందాయి. వాటిలో {pending} పెండింగ్‌లో ఉన్నాయి.'
                if is_te else
                f'You have received {total} quotation{"s" if total != 1 else ""} across your requests, with {pending} pending review.'
            )
        base['speak_text'] = base['reply_text']
        return base

    # 4. Projects intent (strictly scoped to request.user!)
    if _has_any(lower, PROJECT_KEYWORDS):
        base['intent'] = 'view_projects'
        if role == 'guest':
            base['action_url'] = reverse('accounts:login')
            base['action_label'] = 'లాగిన్ అవ్వండి' if is_te else 'Login to View Projects'
            base['reply_text'] = (
                'మీ ప్రాజెక్టులు చూడటానికి దయచేసి ముందుగా లాగిన్ అవ్వండి.'
                if is_te else
                'Please log in to view your projects securely.'
            )
        else:
            qs = (
                Project.objects.filter(worker=user)
                if role == 'worker'
                else Project.objects.filter(customer=user)
            )
            total = qs.count()
            active = qs.filter(status__in=Project.ACTIVE_STATUSES).count()
            completed = qs.filter(status=Project.Status.COMPLETED).count()
            base['action_url'] = reverse('services:project_list')
            base['action_label'] = 'నా ప్రాజెక్టులు తెరవండి' if is_te else 'Open My Projects'
            base['summary_items'] = [
                {'label': 'మొత్తం' if is_te else 'Total', 'value': total},
                {'label': 'యాక్టివ్' if is_te else 'Active', 'value': active},
                {'label': 'పూర్తయినవి' if is_te else 'Completed', 'value': completed},
            ]
            base['reply_text'] = (
                f'మీకు {active} యాక్టివ్ ప్రాజెక్టులు మరియు {completed} పూర్తయిన ప్రాజెక్టులు ఉన్నాయి.'
                if is_te else
                f'You have {active} active project{"s" if active != 1 else ""} and {completed} completed project{"s" if completed != 1 else ""}.'
            )
        base['speak_text'] = base['reply_text']
        return base

    # 5. Dashboard intent
    if _has_any(lower, DASHBOARD_KEYWORDS):
        base['intent'] = 'open_dashboard'
        if role == 'worker':
            base['action_url'] = reverse('accounts:worker_dashboard')
            base['action_label'] = 'వర్కర్ డాష్‌బోర్డ్ తెరవండి' if is_te else 'Open Worker Dashboard'
            base['reply_text'] = (
                'మీ వర్కర్ డాష్‌బోర్డ్‌కు వెళ్లడానికి క్రింది బటన్‌ను క్లిక్ చేయండి.'
                if is_te else
                'Opening your Worker Dashboard link below.'
            )
        elif role == 'customer':
            base['action_url'] = reverse('accounts:customer_dashboard')
            base['action_label'] = 'కస్టమర్ డాష్‌బోర్డ్ తెరవండి' if is_te else 'Open Customer Dashboard'
            base['reply_text'] = (
                'మీ కస్టమర్ డాష్‌బోర్డ్‌కు వెళ్లడానికి క్రింది బటన్‌ను క్లిక్ చేయండి.'
                if is_te else
                'Opening your Customer Dashboard link below.'
            )
        else:
            base['action_url'] = reverse('accounts:login')
            base['action_label'] = 'లాగిన్ అవ్వండి' if is_te else 'Login'
            base['reply_text'] = (
                'మీ డాష్‌బోర్డ్ తెరవడానికి దయచేసి ముందుగా లాగిన్ అవ్వండి.'
                if is_te else
                'Please log in first to open your dashboard.'
            )
        base['speak_text'] = base['reply_text']
        return base

    # 6. Worker Available Jobs / Customer My Requests discovery
    if _has_any(lower, AVAILABLE_JOBS_KEYWORDS) and not (role == 'customer' and _has_any(lower, CREATE_REQUEST_KEYWORDS)):
        if role == 'worker':
            base['intent'] = 'view_available_jobs'
            qs = ServiceRequest.objects.filter(
                status__in=ServiceRequest.DISCOVERABLE_STATUSES
            ).exclude(customer=user)
            params = {}
            if profession:
                qs = qs.filter(profession_required=profession)
                params['profession'] = profession
            if city:
                qs = qs.filter(city__icontains=city)
                params['city'] = city
            count = qs.count()
            url = reverse('services:available_jobs')
            base['action_url'] = f'{url}?{urlencode(params)}' if params else url
            base['action_label'] = 'అందుబాటులో ఉన్న పనులు చూడండి' if is_te else 'Open Available Jobs'
            base['summary_items'] = [{'label': 'ఓపెన్ పనులు' if is_te else 'Open Requests', 'value': count}]
            base['reply_text'] = (
                f'కొటేషన్ కోసం {count} ఓపెన్ సర్వీస్ రిక్వెస్ట్‌లు అందుబాటులో ఉన్నాయి.'
                if is_te else
                f'There {"is" if count == 1 else "are"} {count} open service request{"s" if count != 1 else ""} available for quotation.'
            )
            base['speak_text'] = base['reply_text']
            return base
        elif role == 'customer':
            base['intent'] = 'view_requests'
            count = ServiceRequest.objects.filter(customer=user).count()
            base['action_url'] = reverse('services:request_list')
            base['action_label'] = 'నా రిక్వెస్ట్‌లు తెరవండి' if is_te else 'Open My Requests'
            base['summary_items'] = [{'label': 'నా రిక్వెస్ట్‌లు' if is_te else 'My Requests', 'value': count}]
            base['reply_text'] = (
                f'మీకు మొత్తం {count} సర్వీస్ రిక్వెస్ట్‌లు ఉన్నాయి.'
                if is_te else
                f'You have {count} service request{"s" if count != 1 else ""} in your account.'
            )
            base['speak_text'] = base['reply_text']
            return base

    # 7. Create a service request (ALWAYS asks for confirmation first!)
    if _has_any(lower, CREATE_REQUEST_KEYWORDS):
        base['intent'] = 'create_service_request'
        if role == 'worker':
            base['action_url'] = reverse('services:available_jobs')
            base['action_label'] = 'అందుబాటులో ఉన్న పనులు చూడండి' if is_te else 'View Available Jobs'
            base['reply_text'] = (
                'వర్కర్ ఖాతాతో కొత్త సర్వీస్ రిక్వెస్ట్ పోస్ట్ చేయడం సాధ్యం కాదు. '
                'అందుబాటులో ఉన్న కస్టమర్ పనులను చూడవచ్చు.'
                if is_te else
                'Only customer accounts can post service requests. As a worker, you can browse Available Jobs instead.'
            )
            base['speak_text'] = base['reply_text']
            return base

        if role == 'guest':
            base['action_url'] = reverse('accounts:login')
            base['action_label'] = 'లాగిన్ అవ్వండి' if is_te else 'Login to Post Request'
            base['reply_text'] = (
                'సర్వీస్ రిక్వెస్ట్ ప్రారంభించడానికి దయచేసి కస్టమర్‌గా లాగిన్ అవ్వండి.'
                if is_te else
                'Please log in as a customer to start a service request.'
            )
            base['speak_text'] = base['reply_text']
            return base

        prof_label_en = PROFESSION_LABELS_EN.get(profession, 'Not specified yet')
        prof_label_te = PROFESSION_LABELS_TE.get(profession, 'ఇంకా ఎంచుకోలేదు')
        prefill = {'description': cleaned}
        if profession:
            prefill['profession'] = profession
        if city:
            prefill['city'] = city

        base['requires_confirmation'] = True
        base['extracted'] = {
            'profession_key': profession,
            'profession_label': prof_label_te if is_te else prof_label_en,
            'city': city or ('ఇంకా నమోదు చేయలేదు' if is_te else 'Not specified yet'),
            'description': cleaned,
        }
        base['action_url'] = f"{reverse('services:request_create')}?{urlencode(prefill)}"
        base['action_label'] = 'నిర్ధారించి ఫారమ్ తెరవండి' if is_te else 'Confirm & Open Request Form'
        if is_te:
            base['reply_text'] = (
                f'సేవ: {prof_label_te}. నగరం: {base["extracted"]["city"]}. '
                'ఈ వివరాలతో సర్వీస్ రిక్వెస్ట్ ఫారమ్ తెరవాలా? దయచేసి నిర్ధారించండి. '
                'రిక్వెస్ట్ ఆటోమేటిక్‌గా సబ్మిట్ అవ్వదు.'
            )
        else:
            base['reply_text'] = (
                f'I prepared a draft service request for {prof_label_en}'
                f'{f" in {city}" if city else ""}. '
                'Please confirm below to open the prefilled form — nothing is submitted automatically.'
            )
        base['speak_text'] = base['reply_text']
        return base

    # 8. Find workers intent (by profession keyword or search phrasing)
    if profession or _has_any(lower, FIND_WORKER_KEYWORDS):
        base['intent'] = 'find_workers'
        params = {}
        qs = WorkerProfile.objects.filter(
            user__is_active=True,
            user__profile__account_type=UserProfile.AccountType.WORKER,
        )
        if profession:
            params['profession'] = profession
            qs = qs.filter(profession=profession)
        if city:
            params['city'] = city
            qs = qs.filter(city__icontains=city)

        match_count = qs.count()
        url = reverse('workers:list')
        base['action_url'] = f'{url}?{urlencode(params)}' if params else url
        base['summary_items'] = [{'label': 'కార్మికులు' if is_te else 'Matching Workers', 'value': match_count}]

        if profession:
            label = PROFESSION_LABELS_TE[profession] if is_te else PROFESSION_LABELS_EN[profession]
            base['extracted'] = {'profession_key': profession, 'profession_label': label, 'city': city}
            base['action_label'] = f'{label} కార్మికులను చూడండి' if is_te else f'View {label}s'
            if is_te:
                city_part = f' {city}లో' if city else ''
                base['reply_text'] = f'{city_part} {match_count} {label} ప్రొఫైల్‌లు దొరికాయి. చూడటానికి క్రింది బటన్‌ను నొక్కండి.'
            else:
                city_part = f' in {city}' if city else ''
                base['reply_text'] = f'Found {match_count} {label} profile{"s" if match_count != 1 else ""}{city_part}. Click below to browse them.'
        else:
            base['action_label'] = 'కార్మికులను వెతకండి' if is_te else 'Browse Workers'
            base['reply_text'] = (
                f'KARMIQలో {match_count} నైపుణ్యం గల కార్మికుల ప్రొఫైల్‌లు ఉన్నాయి.'
                if is_te else
                f'There are {match_count} registered skilled worker profiles available to browse.'
            )
        base['speak_text'] = base['reply_text']
        return base

    # 9. Honest fallback when command is not understood
    base['intent'] = 'unknown'
    if is_te:
        base['reply_text'] = (
            'క్షమించండి, ఆ కమాండ్ నాకు అర్థం కాలేదు. '
            'ఉదాహరణకు "నాకు ఒక ప్లంబర్ కావాలి", "నా quotation చూపించు", '
            'లేదా "నా ప్రాజెక్టులు చూపించు" అని ప్రయత్నించండి.'
        )
    else:
        base['reply_text'] = (
            'Sorry, I did not understand that command. '
            'Try saying "Find an electrician near me", "Show my quotations", '
            '"Show my active projects", or "Help".'
        )
    base['speak_text'] = base['reply_text']
    return base
