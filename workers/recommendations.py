"""Transparent, rule-based weighted recommendation engine for KARMIQ workers.

Scores real active WorkerProfile rows on a 0–100 suitability scale using six
weighted factors — no random scores and no external/fake AI APIs.
"""

from dataclasses import dataclass
from decimal import Decimal
import re

from django.db.models import Avg, Count, Q

from accounts.models import UserProfile

from .models import WorkerProfile

# Scoring weights (must sum to 100).
WEIGHTS = {
    'category': 30.0,
    'skills': 25.0,
    'location': 20.0,
    'rating': 15.0,
    'experience': 5.0,
    'budget': 5.0,
}

# Bayesian rating smoothing priors so a single 5-star review does not unfairly
# outrank workers with many strong reviews.
RATING_PRIOR_MEAN = 3.5
RATING_PRIOR_WEIGHT = 2.0

STOP_WORDS = {
    'the', 'and', 'for', 'with', 'that', 'this', 'from', 'need', 'want', 'have',
    'has', 'are', 'was', 'were', 'will', 'would', 'should', 'could', 'please',
    'about', 'into', 'your', 'our', 'some', 'very', 'more', 'near', 'work',
    'job', 'help', 'looking', 'worker', 'service', 'house', 'home', 'flat',
    'room', 'area', 'fix', 'make', 'get', 'done', 'all', 'also', 'can', 'one',
    'two', 'per', 'who', 'any', 'not', 'but', 'they', 'their', 'there', 'here',
}


@dataclass
class RecommendationResult:
    worker: WorkerProfile
    score: int
    average_rating: float | None
    total_reviews: int
    avg_quote_price: Decimal | None
    matched_skills: list[str]
    reasons: list[str]
    breakdown: dict[str, float]
    profile_completion: int
    is_profile_complete: bool


def extract_keywords(text):
    """Extract normalized meaningful keywords (3+ chars, stop-words removed)."""
    if not text:
        return set()
    tokens = re.findall(r'[a-z0-9]+', text.lower())
    return {tok for tok in tokens if len(tok) >= 3 and tok not in STOP_WORDS}


def _score_category(worker, required_category):
    if not required_category:
        return 0.5, None
    if worker.profession == required_category:
        return 1.0, f'Matches your {worker.get_profession_display()} category'
    return 0.0, None


def _score_skills(worker, description):
    keywords = extract_keywords(description)
    worker_skills = worker.skill_list
    if not keywords:
        if worker_skills:
            return 0.5, f'Lists {len(worker_skills)} relevant skill{"s" if len(worker_skills) != 1 else ""}'
        return 0.35, None

    matched_skills = []
    desc_lower = (description or '').lower()
    for skill in worker_skills:
        skill_lower = skill.lower()
        skill_tokens = extract_keywords(skill_lower)
        if skill_lower in desc_lower or (skill_tokens and skill_tokens & keywords):
            matched_skills.append(skill)

    worker_corpus = ' '.join([
        worker.skills or '',
        worker.description or '',
        worker.get_profession_display() if worker.profession else '',
    ])
    worker_tokens = extract_keywords(worker_corpus)
    token_overlap = keywords & worker_tokens

    recall = len(token_overlap) / len(keywords)
    skill_bonus = min(len(matched_skills) * 0.2, 0.4)
    score = min(recall + skill_bonus, 1.0)

    if matched_skills:
        shown = ', '.join(matched_skills[:3])
        return score, matched_skills, f'Matched skills: {shown}'
    if token_overlap:
        shown = ', '.join(sorted(token_overlap)[:3])
        return score, [], f'Profile matches keywords: {shown}'
    if not worker_skills and not (worker.description or '').strip():
        return 0.15, [], 'Skills and bio not yet added'
    return 0.0, [], None


def _score_location(worker, preferred_location):
    if not preferred_location:
        return 0.5, None

    pref_clean = ' '.join(preferred_location.lower().split())
    pref_tokens = set(re.findall(r'[a-z0-9]+', pref_clean))
    city = (worker.city or '').strip().lower()
    locality = (worker.area_locality or '').strip().lower()

    if not city and not locality:
        return 0.25, 'Location not listed on profile'

    city_match = bool(city and (city in pref_clean or pref_clean in city or city in pref_tokens))
    locality_match = bool(
        locality and (locality in pref_clean or pref_clean in locality or any(
            tok in locality for tok in pref_tokens if len(tok) >= 3
        ))
    )

    if city_match and locality_match:
        return 1.0, f'Located in {worker.area_locality}, {worker.city}'
    if locality_match:
        loc_text = f'{worker.area_locality}, {worker.city}' if worker.city else worker.area_locality
        return 0.85, f'Locality match: {loc_text}'
    if city_match:
        loc_text = f'{worker.area_locality}, {worker.city}' if worker.area_locality else worker.city
        return 0.75, f'Works in {worker.city}'
    return 0.0, None


def _score_rating(avg_rating, total_reviews):
    if total_reviews == 0 or avg_rating is None:
        return 0.5, 'No reviews yet (neutral rating baseline)'

    smoothed = (
        (total_reviews * float(avg_rating)) + (RATING_PRIOR_WEIGHT * RATING_PRIOR_MEAN)
    ) / (total_reviews + RATING_PRIOR_WEIGHT)
    normalized = max(0.0, min(smoothed / 5.0, 1.0))
    label = f'Rated {float(avg_rating):.1f}/5 across {total_reviews} review{"s" if total_reviews != 1 else ""}'
    return normalized, label


def _score_experience(years):
    if years is None:
        return 0.2, None
    normalized = min(max(years, 0), 10) / 10.0
    if years > 0:
        return normalized, f'{years} year{"s" if years != 1 else ""} of experience'
    return 0.2, None


def _score_budget(avg_quote_price, budget):
    if budget is None or avg_quote_price is None:
        return 0.5, None

    budget_val = Decimal(str(budget))
    quote_val = Decimal(str(avg_quote_price))
    if budget_val <= 0:
        return 0.5, None

    if quote_val <= budget_val:
        return 1.0, f'Past quotes (~₹{quote_val:.0f}) fit within your ₹{budget_val:.0f} budget'
    ratio = quote_val / budget_val
    if ratio <= Decimal('1.25'):
        return 0.65, f'Past quotes (~₹{quote_val:.0f}) are close to your ₹{budget_val:.0f} budget'
    if ratio <= Decimal('1.5'):
        return 0.35, f'Past quotes (~₹{quote_val:.0f}) are slightly above your budget'
    return 0.1, None


def get_eligible_workers(service_category=''):
    """Return active, non-empty worker profiles eligible for recommendations."""
    qs = (
        WorkerProfile.objects.filter(
            user__is_active=True,
            user__profile__account_type=UserProfile.AccountType.WORKER,
        )
        .exclude(profession='')
        .filter(
            Q(skills__gt='') | Q(city__gt='') | Q(description__gt='')
        )
        .select_related('user', 'user__profile')
        .annotate(
            annotated_avg_rating=Avg('reviews__rating'),
            annotated_review_count=Count('reviews', distinct=True),
        )
    )
    if service_category:
        qs = qs.filter(profession=service_category)
    return qs


def _get_average_quote_map(worker_ids, service_category):
    """Fetch average non-withdrawn quotation prices per worker from real DB data."""
    if not worker_ids:
        return {}
    from services.models import Quotation

    base_qs = Quotation.objects.filter(worker_profile_id__in=worker_ids).exclude(
        status=Quotation.Status.WITHDRAWN
    )
    price_map = {}
    if service_category:
        category_rows = (
            base_qs.filter(service_request__profession_required=service_category)
            .values('worker_profile_id')
            .annotate(avg_price=Avg('estimated_total_price'))
        )
        for row in category_rows:
            price_map[row['worker_profile_id']] = row['avg_price']

    missing_ids = [wid for wid in worker_ids if wid not in price_map]
    if missing_ids:
        fallback_rows = (
            base_qs.filter(worker_profile_id__in=missing_ids)
            .values('worker_profile_id')
            .annotate(avg_price=Avg('estimated_total_price'))
        )
        for row in fallback_rows:
            price_map[row['worker_profile_id']] = row['avg_price']
    return price_map


def recommend_workers(
    service_category='',
    work_description='',
    preferred_location='',
    budget=None,
    limit=10,
):
    """Score and rank real WorkerProfiles from most suitable to least suitable."""
    eligible = list(get_eligible_workers(service_category=service_category))
    if not eligible:
        return []

    quote_map = _get_average_quote_map([w.pk for w in eligible], service_category)
    results = []

    for worker in eligible:
        avg_rating = worker.annotated_avg_rating
        review_count = worker.annotated_review_count or 0
        avg_quote = quote_map.get(worker.pk)

        cat_norm, cat_reason = _score_category(worker, service_category)
        skill_result = _score_skills(worker, work_description)
        if len(skill_result) == 3:
            skill_norm, matched_skills, skill_reason = skill_result
        else:
            skill_norm, skill_reason = skill_result
            matched_skills = []
        loc_norm, loc_reason = _score_location(worker, preferred_location)
        rat_norm, rat_reason = _score_rating(avg_rating, review_count)
        exp_norm, exp_reason = _score_experience(worker.years_of_experience)
        bud_norm, bud_reason = _score_budget(avg_quote, budget)

        breakdown = {
            'category': round(cat_norm * WEIGHTS['category'], 1),
            'skills': round(skill_norm * WEIGHTS['skills'], 1),
            'location': round(loc_norm * WEIGHTS['location'], 1),
            'rating': round(rat_norm * WEIGHTS['rating'], 1),
            'experience': round(exp_norm * WEIGHTS['experience'], 1),
            'budget': round(bud_norm * WEIGHTS['budget'], 1),
        }
        raw_total = sum(breakdown.values())
        score = max(0, min(100, round(raw_total)))

        reasons = [
            reason
            for reason in (cat_reason, skill_reason, loc_reason, rat_reason, exp_reason, bud_reason)
            if reason
        ]
        completion = worker.completion_percentage

        results.append(
            RecommendationResult(
                worker=worker,
                score=score,
                average_rating=round(float(avg_rating), 1) if avg_rating is not None else None,
                total_reviews=review_count,
                avg_quote_price=Decimal(str(round(float(avg_quote), 2))) if avg_quote is not None else None,
                matched_skills=matched_skills,
                reasons=reasons,
                breakdown=breakdown,
                profile_completion=completion,
                is_profile_complete=(completion == 100),
            )
        )

    results.sort(
        key=lambda item: (
            -item.score,
            0 if item.worker.is_available else 1,
            -(item.average_rating or 0.0),
            -(item.worker.years_of_experience or 0),
            item.worker.full_name.lower(),
        )
    )
    return results[:limit] if limit else results
