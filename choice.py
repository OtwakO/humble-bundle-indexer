"""Read this month's products from the public Humble Choice page."""

import calendar
import json
import re
from datetime import datetime
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

MEMBERSHIP = 'https://www.humblebundle.com/membership'
LIBRARY = 'https://www.humblebundle.com/home/library'
TEXT_HEADER = re.compile(rb'([0-9a-f]+):T([0-9a-f]+),')


def _flight_data(soup):
    # The page streams React data in chunks. Decode the JSON strings, never run JS.
    parts = []
    for script in soup.find_all('script'):
        for match in re.finditer(r'self\.__next_f\.push\(\s*(?=\[\s*1\s*,)', script.text):
            chunk, _ = json.JSONDecoder().raw_decode(script.text, match.end())
            parts.append(chunk[1])
    return ''.join(parts).encode('utf-8')


def _product_data(stream):
    texts = {}
    lists = []

    def collect_products(obj):
        if 'subscriptionProducts' in obj:
            lists.append(obj['subscriptionProducts'])
        return obj

    # Model rows end at newlines. Text rows can contain newlines and are followed
    # immediately by the next row ID, so advance by their declared UTF-8 byte count.
    pos = 0
    while pos < len(stream):
        header = TEXT_HEADER.match(stream, pos)
        if header:
            end = header.end() + int(header[2], 16)
            if end > len(stream):
                raise ValueError('Incomplete Choice text record')
            ref = '$' + header[1].decode('ascii')
            texts[ref] = stream[header.end():end].decode('utf-8')
            pos = end
        else:
            end = stream.find(b'\n', pos)
            if end < 0:
                end = len(stream)
            row = stream[pos:end].partition(b':')[2]
            if b'"subscriptionProducts"' in row:
                json.loads(row, object_hook=collect_products)
            pos = end + 1
    if len(lists) != 1 or not isinstance(lists[0], list) or not lists[0]:
        raise ValueError('Expected one nonempty Choice product list')
    return lists[0], texts


def parse_choice(html, today):
    soup = BeautifulSoup(html, 'html.parser')
    # SEO text can still name the previous month. Only trust checkout labels.
    labels = soup.select('a[href="/membership/checkout"]')
    month = re.compile(rf'\b{calendar.month_name[today.month]}\b', re.I)
    if not any(month.search(a.get_text(' ', strip=True)) for a in labels):
        raise ValueError('Cannot confirm this month from the Choice checkout link')

    products, texts = _product_data(_flight_data(soup))
    games = {}
    for item in products:
        key = item['id']
        if not isinstance(key, str) or not key.strip() or key in games or not item['title'].strip():
            raise ValueError('Missing or duplicate Choice product')
        image = item['thumbnail']
        url = urlsplit(image)
        if url.scheme != 'https' or not url.hostname:
            raise ValueError('Invalid Choice thumbnail URL')
        description = item.get('description') or ''
        if description == '$undefined':
            description = ''
        elif re.fullmatch(r'\$[0-9a-f]+', description):
            if description not in texts:
                raise ValueError(f'Missing Choice description {description}')
            description = texts[description]

        end = item.get('endDate')
        if end and end != '$undefined':
            datetime.fromisoformat(end)  # Validate without discarding the offset or time.
        else:
            end = None
        games[key] = {
            'title': item['title'], 'image': image, 'description': description,
            'genres': item['genres'] if isinstance(item.get('genres'), list) else [],
            'user_rating': {}, 'redeem_before': end,
        }
    return games
