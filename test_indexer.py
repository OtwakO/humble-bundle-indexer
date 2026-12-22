import json
import os
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import requests
from bs4 import BeautifulSoup

from archive import monthly_pages, update_archive
from choice import parse_choice
from deadlines import deadlines
from main import build
from render_template import render

TODAY = date(2026, 12, 12)
PRODUCT = {
    'id': 'new', 'title': 'New <Game>', 'thumbnail': 'https://example.org/cover.jpg',
    'endDate': '2027-01-05T00:00:00+00:00', 'description': '$a', 'genres': '$undefined',
}
OLD = {'title': 'Old', 'image': 'https://example.org/old.jpg', 'description': '',
       'genres': ['RPG'], 'user_rating': {'steam_percent|decimal': 0.88}}
ARCHIVE = {'Months': ['2026-11'], 'Games': [{'old': OLD}]}


def page(products, text='<p>Héllo!</p>', extra=''):
    record = f'a:T{len(text.encode()):x},{text}{extra}'
    record += '19:' + json.dumps(['$', '$L8', None, {'subscriptionProducts': products}]) + '\n'
    scripts = ''.join(f'<script>self.__next_f.push({json.dumps([1, chunk])})</script>'
                      for chunk in (record[:9], record[9:]))
    return f'''<a href="/membership/checkout">Get December's Games</a>{scripts}'''


def refresh(archive, html):
    return update_archive(archive, parse_choice(html, TODAY), TODAY)


class ChoiceTests(unittest.TestCase):
    def test_adjacent_text_records_use_bytes_not_character_boundaries(self):
        html = page([{**PRODUCT, 'description': '$b'}], 'café\narcade', 'b:T3,two')
        self.assertEqual(parse_choice(html, TODAY)['new']['description'], 'two')
        with self.assertRaises(ValueError):
            parse_choice(page([PRODUCT], extra='b:Tffff,two'), TODAY)

    def test_platform_punctuation_does_not_hide_earlier_notice(self):
        game = {'tpkds': [{'expiration_date|datetime': '2027-12-01T18:00:00'}],
                'recommendation_copy_dict': {'copy': 'Keys expire. Please claim your key on '
                                                    'Battle.net before June 1st, 2027.'}}
        self.assertEqual(deadlines(game), [date(2027, 6, 1), date(2027, 12, 1)])
        self.assertEqual(deadlines({'recommendation_copy_dict': {
            'copy': 'Claim your prize. Buy before May 1st, 2027.'}}), [])

    def test_refresh_keeps_history_and_updates_in_place(self):
        first = refresh(ARCHIVE, page([PRODUCT]))
        self.assertEqual(first['Games'][0]['new']['description'], '<p>Héllo!</p>')
        self.assertEqual(first['Games'][0]['new']['redeem_before'], PRODUCT['endDate'])
        self.assertEqual(refresh(first, page([PRODUCT])), first)
        updated = refresh(first, page([{**PRODUCT, 'title': 'Edited'}]))
        self.assertEqual(updated['Months'], ['2026-12', '2026-11'])
        self.assertEqual(updated['Games'][1:], ARCHIVE['Games'])
        self.assertEqual(updated['Games'][0]['new']['title'], 'Edited')
        self.assertEqual(ARCHIVE['Months'], ['2026-11'])

    def test_omitted_products_and_metadata_do_not_block_corrections(self):
        bonus = {**PRODUCT, 'id': 'bonus'}
        first = refresh(ARCHIVE, page([PRODUCT, bonus]))
        changed = {**PRODUCT, 'description': None, 'endDate': '2027-02-01T08:00:00+08:00'}
        with self.assertLogs('archive', level='WARNING'):
            current = refresh(first, page([changed]))
        games = current['Games'][0]
        self.assertEqual(games['bonus'], first['Games'][0]['bonus'])
        self.assertEqual(games['new']['description'], '<p>Héllo!</p>')
        self.assertEqual(games['new']['redeem_before'], changed['endDate'])
        self.assertEqual(deadlines(games['new']), [datetime(2027, 2, 1, tzinfo=timezone.utc)])
        with self.assertLogs('archive', level='WARNING'):
            again = refresh(current, page([{**changed, 'endDate': None}, bonus]))
        self.assertEqual(again, current)

    def test_rejects_ambiguous_or_invalid_updates(self):
        first = refresh(ARCHIVE, page([PRODUCT]))
        for html in [page([]), page([PRODUCT, PRODUCT]), page([{**PRODUCT, 'id': 'other'}]),
                     page([{**PRODUCT, 'endDate': 'bad'}]),
                     page([PRODUCT]).replace('December', 'November'), '<html></html>']:
            with self.subTest(html=html), self.assertRaises(ValueError):
                refresh(first, html)
        with self.assertRaises(ValueError):
            refresh(ARCHIVE, page([{**PRODUCT, 'id': 'old'}]))
        with self.assertRaises(ValueError):
            monthly_pages({'Games': ARCHIVE['Games']})
        with self.assertRaises(ValueError):
            monthly_pages({**ARCHIVE, 'Months': ['2026-11', '2026-10']})

    def test_skipped_month_does_not_relabel_history(self):
        archive = {**ARCHIVE, 'Months': ['2026-10']}
        with self.assertLogs('archive', level='WARNING') as logs:
            updated = refresh(archive, page([PRODUCT]))
        self.assertIn('Missing Choice months', logs.output[0])
        self.assertEqual(updated['Months'], ['2026-12', '2026-10'])
        self.assertEqual(monthly_pages(updated)['2026-10'], ARCHIVE['Games'][0])

    def test_deadlines_use_calendar_dates_not_snapshot_countdowns(self):
        old = {'tpkds': [{'expiration_date|datetime': '2027-07-05T17:00:00',
                          'num_days_until_expired': 1, 'is_expired': True}],
               'recommendation_copy_dict': {'copy': 'Please redeem and activate on Steam '
                                                    '<b>before January 6th, 2027.</b>'}}
        self.assertEqual(deadlines(old), [date(2027, 1, 6), date(2027, 7, 5)])
        self.assertEqual(deadlines({'nested_choice_tpkds': {'steam': old['tpkds']}}),
                         [date(2027, 7, 5)])
        self.assertEqual(deadlines({'recommendation_copy_dict': old['recommendation_copy_dict']}),
                         [date(2027, 1, 6)])
        nodate = parse_choice(page([{**PRODUCT, 'endDate': '$undefined'}]), TODAY)['new']
        self.assertEqual(deadlines(nodate), [])

    def test_gallery_shows_earliest_with_conflict_and_escapes_titles(self):
        data = refresh(ARCHIVE, page([PRODUCT]))
        data['Games'][0]['new']['tpkds'] = [{'expiration_date|datetime': '2027-03-01T00:00:00'}]
        soup = BeautifulSoup(render(data), 'html.parser')
        self.assertEqual(soup.select('h3')[0].text, 'New <Game>')
        self.assertEqual([t['datetime'] for t in soup.select('.deadline time')],
                         [PRODUCT['endDate'], '2027-03-01'])
        self.assertIn('Verify', soup.select('.conflict')[0].text)
        self.assertEqual(soup.select('#month-2026-11 .unknown')[0].text, 'No deadline listed')
        self.assertEqual(soup.select('.rating')[0].text, '88%')

    @patch('main.requests.get')
    def test_interrupted_gallery_replacement_can_recover_offline(self, get):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'result.json'
            gallery = root / 'output' / 'index.html'
            source.write_text(json.dumps(ARCHIVE))
            gallery.parent.mkdir()
            gallery.write_text('previous')
            if os.name == 'posix':
                gallery.chmod(0o644)
            get.return_value.content = page([PRODUCT]).encode()
            replace = Path.replace

            def fail_gallery(path, target):
                if target == gallery:
                    raise PermissionError('gallery locked')
                return replace(path, target)

            with patch.object(Path, 'replace', fail_gallery), self.assertRaises(PermissionError) as err:
                build(root, TODAY)
            self.assertIn('--render-only', str(err.exception.__notes__))
            self.assertEqual(gallery.read_text(), 'previous')
            self.assertEqual(json.loads(source.read_text())['Months'][0], '2026-12')
            self.assertEqual(list(gallery.parent.iterdir()), [gallery])
            get.reset_mock()
            build(root, TODAY, render_only=True)
            get.assert_not_called()
            self.assertIn('December 2026', gallery.read_text(encoding='utf-8'))
            if os.name == 'posix':
                self.assertEqual(gallery.stat().st_mode & 0o777, 0o644)

    @patch('main.requests.get')
    def test_failed_download_or_render_preserves_both_files(self, get):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'result.json'
            gallery = root / 'output' / 'index.html'
            gallery.parent.mkdir()
            source.write_text(json.dumps(ARCHIVE))
            gallery.write_text('previous')
            get.return_value.raise_for_status.side_effect = requests.HTTPError('404')
            with self.assertRaises(requests.HTTPError):
                build(root, TODAY)
            get.return_value.raise_for_status.side_effect = None
            get.return_value.content = b'not the membership page'
            with self.assertRaises(ValueError):
                build(root, TODAY)
            get.return_value.content = page([PRODUCT]).encode()
            with patch('main.render', side_effect=ValueError), self.assertRaises(ValueError):
                build(root, TODAY)
            self.assertEqual(source.read_text(), json.dumps(ARCHIVE))
            self.assertEqual(gallery.read_text(), 'previous')
            get.reset_mock()
            build(root, TODAY, render_only=True)
            get.assert_not_called()
            self.assertIn('November 2026', gallery.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
