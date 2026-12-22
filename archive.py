"""Keep month labels paired with their products, including across missed runs."""

import logging
from datetime import date

from dateutil.relativedelta import relativedelta

log = logging.getLogger(__name__)


def monthly_pages(archive):
    # Keep the existing JSON layout for readers of Games. Do not infer dates
    # from the position of a page: a missing month would shift all older labels.
    months = archive.get('Months')
    if not months or months != sorted(set(months), reverse=True):
        raise ValueError('Expected unique, newest-first Months in result.json')
    pages = dict(zip(months, archive['Games'], strict=True))
    for month, games in pages.items():
        date.fromisoformat(month + '-01')
        if not isinstance(games, dict) or not games:
            raise ValueError(f'Invalid game list for {month}')
    return pages


def _refresh(previous, incoming):
    if previous.keys().isdisjoint(incoming):
        raise ValueError('No products match the saved selection for this month')
    merged = previous.copy()
    missing = previous.keys() - incoming.keys()
    if missing:
        log.warning('Keeping %d previously listed products omitted from this refresh', len(missing))
    for key, game in incoming.items():
        old = previous.get(key, {})
        if old.get('redeem_before') and not game.get('redeem_before'):
            log.warning('Keeping previously listed deadline for %s', key)
        # A partial response is not evidence that a field or offer was withdrawn.
        record = {**old, **game}
        for field in ('redeem_before', 'description', 'genres', 'user_rating'):
            if old.get(field) and not game.get(field):
                record[field] = old[field]
        merged[key] = record
    return merged


def update_archive(archive, games, today):
    pages = monthly_pages(archive)
    current = today.strftime('%Y-%m')
    latest = next(iter(pages))
    if current < latest:
        raise ValueError('Archive is newer than the requested month')
    if current == latest:
        pages[current] = _refresh(pages[current], games)
    else:
        if games.keys() == pages[latest].keys():
            raise ValueError('Choice products have not rolled over yet')
        if date.fromisoformat(latest + '-01') + relativedelta(months=1) < today.replace(day=1):
            log.warning('Missing Choice months between %s and %s; only the current month can be fetched',
                        latest, current)
        pages = {current: games, **pages}
    return {**archive, 'Months': list(pages), 'Games': list(pages.values())}
