#!/usr/bin/env python3
"""Prepare or verify the two MQSim replay rates for the selected study volumes."""

import argparse
import hashlib
import json
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

HERE = Path(__file__).resolve().parent
CATALOG = json.loads((HERE / 'manifest.json').read_text())
SOURCES = CATALOG['sources']


def check_hash(path, expected):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    if digest.hexdigest() != expected:
        raise ValueError(f'{path}: expected SHA-256 {expected}, got {digest.hexdigest()}')


def files(info):
    yield from info['variants'].values()
    if info['mapping']:
        yield info['mapping']


def verify(directory, info):
    for item in files(info):
        check_hash(directory / item['file'], item['sha256'])
    print(f"{info['trace']}: {info['requests']:,} requests, both replay rates verified", flush=True)


def five_columns(source):
    with source.open('rb') as stream:
        for line in stream:
            yield tuple(map(int, line.split()))


def sector_range(offset, length):
    offset, length = int(offset), int(length)
    if offset % 512 or length % 512:
        raise ValueError('Unaligned byte offset or length')
    return offset // 512, length // 512


def msr_rows(root, info):
    """Support the original seven-field MSR CSV or its member in msr.zip."""
    member = f"msr/{info['display']}.csv"
    with ExitStack() as stack:
        if (root / member).is_file():
            stream = stack.enter_context((root / member).open('rb'))
        elif (root / 'msr.zip').is_file():
            archive = stack.enter_context(ZipFile(root / 'msr.zip'))
            stream = stack.enter_context(archive.open(member))
        else:
            raise FileNotFoundError(f"Supply {info['source_path']}, {member} or msr.zip under {root}")
        for line in stream:
            t, _, dev, op, offset, length, _ = line.split(b',')
            if op not in (b'Read', b'Write'):
                raise ValueError(f'{member}: unknown operation {op!r}')
            yield int(t), int(dev), *sector_range(offset, length), int(op == b'Read')


def split_alibaba(csv_path, root, names):
    """Stream selected disks from a timestamp-ordered, uncompressed block trace."""
    selected = {name[3:].encode('ascii'): SOURCES[name] for name in names}
    origins = {}
    with ExitStack() as stack:
        stream = sys.stdin.buffer if csv_path == '-' else stack.enter_context(open(csv_path, 'rb'))
        outputs = {}
        for disk, info in selected.items():
            path = root / info['source_path']
            path.parent.mkdir(parents=True, exist_ok=True)
            outputs[disk] = stack.enter_context(path.open('wb'))
        for line in stream:
            disk, _, payload = line.partition(b',')
            if disk not in selected:
                continue
            op, offset, length, us = payload.split(b',')
            if op not in (b'R', b'W'):
                raise ValueError(f'Unknown operation {op!r}')
            us = int(us)
            ns = (us - origins.setdefault(disk, us)) * 1000
            if ns >= 86_400_000_000_000:
                del selected[disk]
                if not selected:
                    break
                continue
            lba, sectors = sector_range(offset, length)
            outputs[disk].write(f"{ns} 0 {lba} {sectors} {int(op == b'R')}\n".encode('ascii'))


def compact_blocks(source, stage, mapping):
    """Rank every touched 9 MiB region by its original address."""
    width = mapping['sectors_per_block']
    used = set()
    for _, _, lba, size, _ in five_columns(source):
        used.update(range(lba // width, (lba + size - 1) // width + 1))
    ordered = sorted(used)
    with (stage / mapping['file']).open('wb') as stream:
        for block in ordered:
            stream.write(f'{block}\n'.encode('ascii'))
    return {block: rank for rank, block in enumerate(ordered)}


def prepare(root, stage, info):
    source = root / info['source_path']
    if source.is_file():
        check_hash(source, info['source_sha256'])
        rows = five_columns(source)
    elif info['family'] == 'MSRC':
        rows = msr_rows(root, info)
    else:
        raise FileNotFoundError(source)

    if info['mapping']:
        width = info['mapping']['sectors_per_block']
        ranks = compact_blocks(source, stage, info['mapping'])

    variants = info['variants']
    horizon = (info['requests'] - 1) * 25_000
    previous = -1
    count = 0
    with (stage / variants['native']['file']).open('wb') as native, \
            (stage / variants['40k']['file']).open('wb') as pressure:
        for count, (tick, dev, lba, size, op) in enumerate(rows, 1):
            t = (tick - info['first_source_tick']) * info['tick_ns']
            if t < previous or dev != info['source_device'] or size < 1 or op not in (0, 1):
                raise ValueError(f"{info['trace']}: invalid request {count}")
            previous = t
            if info['mapping']:
                block, offset = divmod(lba, width)
                lba = ranks[block] * width + offset
            payload = f' {dev} {lba} {size} {op}\n'.encode('ascii')
            native.write(str(t).encode('ascii') + payload)
            scaled = t * horizon // info['duration_ns']
            pressure.write(str(scaled).encode('ascii') + payload)
    if count != info['requests']:
        raise ValueError(f"{info['trace']}: expected {info['requests']} records, got {count}")
    verify(stage, info)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--source-root', type=Path, help='directory with the source layout in README.md')
    mode.add_argument('--alibaba-csv', help='original Alibaba CSV file or - for stdin')
    mode.add_argument('--verify', action='store_true', help='check already prepared files without writing')
    parser.add_argument('--output', type=Path, default=HERE / 'inputs', help='replay directory')
    parser.add_argument('--traces', nargs='+', choices=SOURCES, help='limit to one or more volume IDs')
    args = parser.parse_args()
    out = args.output.resolve()
    if out == HERE:
        parser.error('Choose a separate output directory to preserve the reference manifest.')
    manifest = out / 'manifest.json'
    existing = {}
    if args.verify or manifest.exists():
        existing = json.loads(manifest.read_text())['sources']
        if not existing or any(k not in SOURCES or SOURCES[k] != v for k, v in existing.items()):
            parser.error('Output manifest does not match the study. Choose a different directory.')
    if args.verify:
        for name in args.traces or existing:
            if name not in existing:
                parser.error(f'{name} is absent from {manifest}')
            verify(out, SOURCES[name])
        return

    available = [k for k, v in SOURCES.items() if not args.alibaba_csv or v['family'] == 'Alibaba']
    names = list(dict.fromkeys(args.traces or available))
    if any(name not in available for name in names):
        parser.error('--alibaba-csv only accepts Alibaba volumes')
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out) as tmp:
        stage = Path(tmp)
        root = args.source_root
        if args.alibaba_csv:
            root = stage / 'raw'
            split_alibaba(args.alibaba_csv, root, names)
        for name in names:
            prepare(root, stage, SOURCES[name])
        for name in existing.keys() - set(names):
            verify(out, SOURCES[name])
        included = {k: v for k, v in SOURCES.items() if k in names or k in existing}
        (stage / 'manifest.json').write_text(json.dumps(dict(CATALOG, sources=included), indent=2) + '\n')
        for name in names:
            for item in files(SOURCES[name]):
                (stage / item['file']).replace(out / item['file'])
        (stage / 'manifest.json').replace(manifest)
    print(f'Wrote {manifest}')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, BadZipFile) as exc:
        sys.exit(f'prepare.py: {exc}')
