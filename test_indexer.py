import json
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import requests
from bs4 import BeautifulSoup

from choice import archive_months, parse_choice, update_archive
from main import build
from render_template import deadlines, render

TODAY = date(2026, 12, 12)
PRODUCT = {
    'id': 'new', 'title': 'New <Game>', 'thumbnail': 'https://example.org/cover.jpg',
    'endDate': '2027-01-05T00:00:00+00:00', 'description': '$a', 'genres': '$undefined',
}
OLD = {'title': 'Old', 'image': 'https://example.org/old.jpg', 'description': '',
       'genres': ['RPG'], 'user_rating': {'steam_percent|decimal': 0.88}}
ARCHIVE = {'Months': ['2026-11'], 'Games': [{'old': OLD}]}


def page(products):
    text = '<p>Héllo!</p>'
    record = f'a:T{len(text.encode()):x},{text}' + json.dumps({'subscriptionProducts': products})
    scripts = ''.join(f'<script>self.__next_f.push({json.dumps([1, chunk])})</script>'
                      for chunk in (record[:9], record[9:]))
    return f'''<a href="/membership/checkout">Get December's Games</a>{scripts}'''


class ChoiceTests(unittest.TestCase):
    def test_refresh_keeps_history_and_updates_in_place(self):
        first = update_archive(ARCHIVE, page([PRODUCT]), TODAY)
        self.assertEqual(first['Games'][0]['new']['description'], '<p>Héllo!</p>')
        self.assertEqual(first['Games'][0]['new']['redeem_before'], '2027-01-05')
        self.assertEqual(update_archive(first, page([PRODUCT]), TODAY), first)
        updated = update_archive(first, page([{**PRODUCT, 'title': 'Edited'}]), TODAY)
        self.assertEqual(updated['Months'], ['2026-12', '2026-11'])
        self.assertEqual(updated['Games'][1:], ARCHIVE['Games'])
        self.assertEqual(updated['Games'][0]['new']['title'], 'Edited')
        self.assertEqual(ARCHIVE['Months'], ['2026-11'])

    def test_rejects_ambiguous_or_partial_updates(self):
        first = update_archive(ARCHIVE, page([PRODUCT]), TODAY)
        for html in [page([]), page([PRODUCT, PRODUCT]), page([{**PRODUCT, 'id': 'other'}]),
                     page([{**PRODUCT, 'endDate': None}]), page([{**PRODUCT, 'endDate': 'bad'}]),
                     page([PRODUCT]).replace('December', 'November'), '<html></html>']:
            with self.subTest(html=html), self.assertRaises(ValueError):
                update_archive(first, html, TODAY)
        with self.assertRaises(ValueError):
            update_archive(ARCHIVE, page([{**PRODUCT, 'id': 'old'}]), TODAY)
        with self.assertRaises(ValueError):
            archive_months({'Games': ARCHIVE['Games']})

    def test_skipped_month_does_not_relabel_history(self):
        archive = {**ARCHIVE, 'Months': ['2026-10']}
        self.assertEqual(update_archive(archive, page([PRODUCT]), TODAY)['Months'],
                         ['2026-12', '2026-10'])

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
        data = update_archive(ARCHIVE, page([PRODUCT]), TODAY)
        data['Games'][0]['new']['tpkds'] = [{'expiration_date|datetime': '2027-03-01T00:00:00'}]
        soup = BeautifulSoup(render(data), 'html.parser')
        self.assertEqual(soup.select('h3')[0].text, 'New <Game>')
        self.assertEqual(soup.select('.deadline time')[0]['datetime'], '2027-01-05')
        self.assertIn('2027-03-01', soup.select('.conflict')[0].text)
        self.assertEqual(soup.select('#month-2026-11 .unknown')[0].text, 'No deadline listed')
        self.assertEqual(soup.select('.rating')[0].text, '88%')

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
