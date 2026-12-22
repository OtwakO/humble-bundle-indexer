"""Read the public Choice page and merge it into the monthly archive."""

import calendar
import json
import re
from datetime import date, datetime
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from dateutil.relativedelta import relativedelta

MEMBERSHIP = 'https://www.humblebundle.com/membership'
LIBRARY = 'https://www.humblebundle.com/home/library'


def _flight_data(soup):
    # The page streams React data in chunks. Decode the JSON strings, never run JS.
    parts = []
    for script in soup.find_all('script'):
        for match in re.finditer(r'self\.__next_f\.push\(\s*(?=\[1,)', script.text):
            chunk, _ = json.JSONDecoder().raw_decode(script.text, match.end())
            parts.append(chunk[1])
    return ''.join(parts)


def _description(value, stream):
    if not value or value == '$undefined':
        return ''
    if not re.fullmatch(r'\$[0-9a-f]+', value):
        return value
    # React text records use hexadecimal UTF-8 byte lengths, not character counts.
    ref = value[1:].encode()
    match = re.search(rb'(?<![0-9a-f])' + ref + rb':T([0-9a-f]+),', stream)
    if not match:
        raise ValueError(f'Missing description record {value}')
    size = int(match[1], 16)
    data = stream[match.end():match.end() + size]
    if len(data) != size:
        raise ValueError('Incomplete description record')
    return data.decode()


def parse_choice(html, today):
    soup = BeautifulSoup(html, 'html.parser')
    # The SEO description can still name last month's selection after rollover.
    labels = [a.get_text(' ', strip=True) for a in soup.select('a[href="/membership/checkout"]')]
    if not any(re.fullmatch(rf"Get {calendar.month_name[today.month]}['’]s Games", label, re.I)
               for label in labels):
        raise ValueError('Cannot confirm this month from the Choice checkout link')

    flight = _flight_data(soup)
    matches = list(re.finditer(r'"subscriptionProducts"\s*:\s*(?=\[)', flight))
    if len(matches) != 1:
        raise ValueError('Expected one Choice product list')
    products, _ = json.JSONDecoder().raw_decode(flight, matches[0].end())
    if not products:
        raise ValueError('Empty Choice product list')

    stream = flight.encode()
    games = {}
    for item in products:
        key = item['id']
        if not isinstance(key, str) or not key.strip() or key in games or not item['title'].strip():
            raise ValueError('Missing or duplicate Choice product')
        image = item['thumbnail']
        url = urlsplit(image)
        if url.scheme != 'https' or not url.hostname:
            raise ValueError('Invalid Choice thumbnail URL')
        end = item.get('endDate')
        if end and end != '$undefined':
            end = datetime.fromisoformat(end).date().isoformat()
        else:
            end = None
        games[key] = {
            'title': item['title'], 'image': image,
            'description': _description(item.get('description'), stream),
            'genres': item['genres'] if isinstance(item.get('genres'), list) else [],
            'user_rating': {}, 'redeem_before': end,
        }
    return games


def archive_months(archive):
    games = archive['Games']
    months = archive.get('Months')
    if months is None:
        # Only the verified, contiguous Dec 2019–Nov 2026 snapshot lacks labels.
        if (len(games) != 84 or 'yakuza6_song_of_life' not in games[0]
                or 'ancestorslegacy' not in games[-1]):
            raise ValueError('Unrecognized unlabeled archive; restore the November 2026 snapshot')
        months = [(date(2026, 11, 1) - relativedelta(months=i)).strftime('%Y-%m')
                  for i in range(len(games))]
    if not games or len(months) != len(games) or months != sorted(set(months), reverse=True):
        raise ValueError('Invalid archive month labels')
    for month in months:
        date.fromisoformat(month + '-01')
    return months


def update_archive(archive, html, today):
    months = archive_months(archive)
    current = today.strftime('%Y-%m')
    games = parse_choice(html, today)
    pages = archive['Games']
    if current < months[0]:
        raise ValueError('Archive is newer than the requested month')
    if current == months[0]:
        if pages[0].keys() - games.keys() or any(
            old.get('redeem_before') and not games[key]['redeem_before']
            for key, old in pages[0].items()
        ):
            raise ValueError('Refusing to drop products or deadlines on refresh')
        pages, months = pages[1:], months[1:]
    if pages and games.keys() == pages[0].keys():
        raise ValueError('Choice products have not rolled over yet')
    return {**archive, 'Games': [games, *pages], 'Months': [current, *months]}
