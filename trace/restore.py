#!/usr/bin/env python3
"""Restore both arrival schedules for all included workloads, without network access."""

import argparse
import json
import lzma
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from prepare import HERE, SOURCES, check_hash, files, verify


def restore(stage, name, info):
    parts = sorted((HERE / 'workloads').glob(f'{name}-*.trace.xz'))
    if not parts:
        raise FileNotFoundError(f'Missing compressed workload parts for {name}')
    variants = info['variants']
    horizon = (info['requests'] - 1) * 25_000
    with (stage / variants['native']['file']).open('wb') as native, \
            (stage / variants['40k']['file']).open('wb') as pressure:
        for part in parts:
            with lzma.open(part, 'rb') as rows:
                for row in rows:
                    native.write(row)
                    tick, payload = row.split(b' ', 1)
                    scaled = int(tick) * horizon // info['duration_ns']
                    pressure.write(str(scaled).encode('ascii') + b' ' + payload)
    if info['mapping']:
        filename = info['mapping']['file']
        with lzma.open(HERE / 'workloads' / (filename + '.xz'), 'rb') as source, \
                (stage / filename).open('wb') as output:
            shutil.copyfileobj(source, output)
    verify(stage, info)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=HERE / 'inputs', help='replay directory')
    out = parser.parse_args().output.resolve()
    if out in (HERE, HERE / 'workloads'):
        parser.error('Choose a separate directory for the replay files.')
    out.mkdir(parents=True, exist_ok=True)
    manifest = out / 'manifest.json'
    if manifest.exists():
        previous = json.loads(manifest.read_text())['sources']
        if any(SOURCES.get(k) != v for k, v in previous.items()):
            parser.error('Output manifest differs from this study. Choose a different directory.')
    # Validate existing inputs before adding any files. Keep matching copies.
    missing = []
    for info in SOURCES.values():
        for item in files(info):
            path = out / item['file']
            if path.exists():
                check_hash(path, item['sha256'])
            else:
                missing.append(path)
    with TemporaryDirectory(dir=out) as tmp:
        stage = Path(tmp)
        for name, info in SOURCES.items():
            restore(stage, name, info)
        shutil.copyfile(HERE / 'manifest.json', stage / 'manifest.json')
        for path in missing:
            (stage / path.name).replace(path)
        (stage / 'manifest.json').replace(manifest)
    print(f'Restored {len(SOURCES)} workloads in {out}')


if __name__ == '__main__':
    try:
        main()
    except (EOFError, KeyError, ValueError, OSError, lzma.LZMAError) as exc:
        sys.exit(f'restore.py: {exc}')
