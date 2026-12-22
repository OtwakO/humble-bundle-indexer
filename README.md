# Humble Choice Indexer

Open [the gallery](output/index.html) in a browser to browse past Choice selections. Enable JavaScript for the next 30 days of reminders. The gallery uses public listings, not your account or redemption history.

**Redeem and activate before the earliest listed deadline.** Exact cutoffs are shown in UTC. Older listings without a timezone show a date only and stay on the reminder list through that local day. If Humble lists conflicting dates, a later reminder is a reason to [check your library](https://www.humblebundle.com/home/library), not a guarantee the key still works. No listed date does not mean a key never expires.

## Refresh or recover

Use Python 3.11 or newer. From the repository directory containing `requirements.txt`:

```sh
python -m pip install -r requirements.txt
python main.py
```

Keep the tracked `result.json`: it is the historical archive, not a disposable cache. A refresh reads [the current month](https://www.humblebundle.com/membership) and preserves prior months. If the selection hasn’t rolled over, try again after it changes. A missed month cannot be reconstructed from the current page. Historical deadlines are snapshots; ratings and genres appear only when available.

If the archive was saved but the gallery could not be replaced, resolve the file error and run `python main.py --render-only`. This rebuilds the HTML without fetching data. Run only one local update at a time.

Run `python -m unittest -v` for the offline regression tests. The scheduled workflow runs them before refreshing the archive and publishing the gallery.
