"""Prepare public Choice records for the static gallery."""

import re
from datetime import date
from pathlib import Path

from bs4 import BeautifulSoup
from dateutil.parser import parse
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from choice import LIBRARY, MEMBERSHIP, archive_months

TEMPLATES = Path(__file__).parent / 'templates'
NOTICE = re.compile(
    r'\b(?:redeem|claim)\b[^.!?]{0,65}\bbefore\s+([A-Za-z]+ \d{1,2}(?:st|nd|rd|th)?,? 20\d\d)\b',
    re.IGNORECASE,
)


def deadlines(game):
    # Old countdowns and is_expired flags are snapshots, not today's status.
    dates = set()
    if game.get('redeem_before'):
        dates.add(date.fromisoformat(game['redeem_before']))
    keys = list(game.get('tpkds', []))
    for group in game.get('nested_choice_tpkds', {}).values():
        keys.extend(group)
    for key in keys:
        if stamp := key.get('expiration_date|datetime'):
            dates.add(date.fromisoformat(stamp.split('T')[0]))

    # Some legacy records only have a written notice; others disagree with it.
    copy = (game.get('recommendation_copy_dict') or {}).get('copy')
    if copy:
        notice = ' '.join(BeautifulSoup(copy, 'html.parser').get_text(' ').split())
        for match in NOTICE.finditer(notice):
            dates.add(parse(match[1]).date())
    return sorted(dates)


def _card(game):
    text = BeautifulSoup(game['description'], 'html.parser').get_text(' ', strip=True)
    words = text.split()
    rating = game['user_rating'].get('steam_percent|decimal')
    return {
        'title': game['title'], 'cover': game['image'],
        'rating': f'{float(rating):.0%}' if rating is not None else None,
        'genre': ', '.join(game['genres']),
        'description': ' '.join(words[:50]) + ('…' if len(words) > 50 else ''),
        'dates': deadlines(game),
    }


def render(archive):
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True,
                      undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
    pages = []
    for month, games in zip(archive_months(archive), archive['Games']):
        pages.append({
            'id': month, 'label': date.fromisoformat(month + '-01').strftime('%B %Y'),
            'games': [_card(game) for game in games.values()],
        })
    return env.get_template('gallery.html').render(pages=pages, library=LIBRARY, membership=MEMBERSHIP)
