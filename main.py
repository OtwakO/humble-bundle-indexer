"""Refresh the current month's Choice games, or rebuild from the saved archive."""

import argparse
import json
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

import requests

from choice import MEMBERSHIP, update_archive
from render_template import render

ROOT = Path(__file__).resolve().parent


def build(root, today, *, render_only=False):
    source = root / 'result.json'
    output = root / 'output' / 'index.html'
    archive = json.loads(source.read_text(encoding='utf-8'))
    if not render_only:
        response = requests.get(MEMBERSHIP, timeout=(5, 20))
        response.raise_for_status()
        archive = update_archive(archive, response.content, today)

    gallery = render(archive)
    output.parent.mkdir(exist_ok=True)
    # Stage both before replacing either. If interrupted between replacements,
    # the archive is authoritative and --render-only repairs the gallery offline.
    files = {}
    if not render_only:
        files[source] = json.dumps(archive, indent=2)
    files[output] = gallery
    with ExitStack() as cleanup:
        staged = {}
        for target, content in files.items():
            with NamedTemporaryFile('w', encoding='utf-8', newline='\n', dir=target.parent, delete=False) as f:
                path = Path(f.name)
                cleanup.callback(path.unlink, missing_ok=True)
                f.write(content)
            staged[target] = path
        for target, path in staged.items():
            path.replace(target)
    print(f"Rendered {len(archive['Games'])} months to {output}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--render-only', action='store_true', help='Rebuild without requesting new games')
    args = parser.parse_args()
    build(ROOT, datetime.now(timezone.utc).date(), render_only=args.render_only)
