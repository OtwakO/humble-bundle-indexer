"""Prepare public Choice records for the static gallery."""

from datetime import date
from pathlib import Path

from bs4 import BeautifulSoup
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from archive import monthly_pages
from choice import LIBRARY, MEMBERSHIP
from deadlines import deadlines

TEMPLATES = Path(__file__).parent / 'templates'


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
    for month, games in monthly_pages(archive).items():
        pages.append({
            'id': month, 'label': date.fromisoformat(month + '-01').strftime('%B %Y'),
            'games': [_card(game) for game in games.values()],
        })
    return env.get_template('gallery.html').render(pages=pages, library=LIBRARY, membership=MEMBERSHIP)
