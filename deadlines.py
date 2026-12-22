"""Interpret Humble's deadline evidence, independent of when the gallery is built."""

import re
from datetime import datetime, timezone

from bs4 import BeautifulSoup
from dateutil.parser import parse

# Limit the match to a redemption instruction. Periods inside names such as
# Battle.net are not sentence boundaries, and unrelated coupon dates do not count.
NOTICE = re.compile(
    r'\b(?:redeem|claim)\b(?:[^.!?]|\.(?=\w)){0,80}\bbefore\s+'
    r'([A-Za-z]+ \d{1,2}(?:st|nd|rd|th)?,? 20\d\d)\b', re.IGNORECASE,
)


def deadlines(game):
    """Return distinct dates or exact UTC cutoffs; never guess a legacy timezone."""
    days = set()
    instants = set()
    keys = list(game.get('tpkds', []))
    for group in game.get('nested_choice_tpkds', {}).values():
        keys.extend(group)
    stamps = [key.get('expiration_date|datetime') for key in keys]
    stamps.append(game.get('redeem_before'))
    for stamp in stamps:
        if not stamp:
            continue
        moment = datetime.fromisoformat(stamp)
        if moment.tzinfo is None:
            days.add(moment.date())
        else:
            instants.add(moment.astimezone(timezone.utc))

    copy = (game.get('recommendation_copy_dict') or {}).get('copy')
    if copy:
        notice = ' '.join(BeautifulSoup(copy, 'html.parser').get_text(' ').split())
        for match in NOTICE.finditer(notice):
            days.add(parse(match[1]).date())

    days.difference_update(moment.date() for moment in instants)
    return sorted([*days, *instants], key=lambda value: value.isoformat())
