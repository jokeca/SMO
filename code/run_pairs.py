"""Replay complete workloads, retain checked page/host metrics, and pair Full with Reduced."""

import argparse
import csv
import fcntl
import gzip
import hashlib
import itertools
import json
import os
import shutil
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BINARY = HERE / 'MQSim/MQSim'
DEVICE = HERE / 'config/device.xml'
WORKLOAD = HERE / 'config/workload.xml'
TABLE = HERE / 'config/chip_c_retry_system.csv'
RATES = ('native', '40k')
THRESHOLDS = {'cost': 5 / 41, '020': 0.20, '030': 0.30, '040': 0.40, '060': 0.60}
SEEDS = (17, 43, 101)
IO_FIELDS = ('flow', 'request', 'read', 'arrival_ns', 'enqueue_ns', 'completion_ns', 'bytes')
PROFILES = ('resident', 'per_read')
MODES = ('full', 'reduced')
COUNTERS = (
    'Total_GC_Executions',
    'Total_WL_Executions',
    'Issued_Flash_Erase_CMD',
    'CMT_Misses',
    'Issued_Flash_Multiplane_Read_CMD',
)
PAIR_METRICS = (
    'mean_us',
    'p99_us',
    'p999_us',
    'iops',
    'mib_s',
    'trim_mean_us',
    'trim_p99_us',
    'trim_p999_us',
    'trim_iops',
)
LOGICAL_SECTORS = int(531 * 2**30 * 0.93 / 512)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def records(path):
    with path.open(newline='') as f:
        return list(csv.DictReader(f))


def save_csv(path, rows):
    with path.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def decision_table(table, threshold):
    fp = sum(float(c['reduced']) >= threshold > float(c['full']) for c in table)
    fn = sum(float(c['full']) >= threshold > float(c['reduced']) for c in table)
    return {
        'false_positive_cells': fp,
        'false_negative_cells': fn,
        'equal_weight_mismatch_pct': 100 * (fp + fn) / len(table),
    }


def sha256(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(2**20), b''):
            h.update(block)
    return h.hexdigest()


@contextmanager
def locked(path):
    with path.open('a') as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        yield


@dataclass
class Trace:
    name: str
    rate: str
    path: Path
    data: np.ndarray
    trace_hash: str
    writes_path: Path
    writes_hash: str
    total_pages: int
    fresh_pages: int


def prepare_trace(name, info, inputs, output, rates):
    variants = {}
    baseline = None
    for rate in dict.fromkeys(rates):
        variant = info['variants'][rate]
        path = inputs / variant['file']
        digest = sha256(path)
        require(digest == variant['sha256'], f'{name}/{rate}: input hash')
        arr = np.loadtxt(path, dtype='int64', ndmin=2)
        require(arr.shape == (info['requests'], 5), f'{name}/{rate}: row count/format')
        require(
            bool(np.all((arr[:, 3] > 0) & (arr[:, 2] >= 0) & (arr[:, 2] + arr[:, 3] <= LOGICAL_SECTORS))),
            f'{name}: request extent',
        )
        require(arr[0, 0] == 0 and bool(np.all(np.diff(arr[:, 0]) >= 0)), f'{name}: timestamps')
        if baseline is None:
            baseline = arr
            require(
                np.count_nonzero(arr[:, 4] == 1) == info['reads']
                and np.count_nonzero(arr[:, 4] == 0) == info['writes'],
                f'{name}: read/write count',
            )
        else:
            require(np.array_equal(baseline[:, 1:], arr[:, 1:]), f'{name}: time scaling changed requests')
        variants[rate] = (path, arr, digest)

    writes = {}
    total = fresh = 0
    for seq, row in enumerate(baseline, 1):
        sector, size, read = map(int, row[2:])
        pages = range(sector // 32, (sector + size - 1) // 32 + 1)
        if read:
            total += len(pages)
            fresh += sum(page in writes for page in pages)
        else:
            for page in pages:
                writes.setdefault(page, seq)
    directory = output / 'first_writes'
    directory.mkdir(parents=True, exist_ok=True)
    writes_path = directory / (name + '.csv')
    with tempfile.NamedTemporaryFile(mode='w', dir=directory, newline='', delete=False) as stream:
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow(('flow', 'lpa', 'first_write_request'))
        writer.writerows((0, lpa, first) for lpa, first in sorted(writes.items()))
        temp = Path(stream.name)
    os.replace(temp, writes_path)
    writes_hash = sha256(writes_path)
    return {
        rate: Trace(
            name, rate, path.resolve(), arr, digest, writes_path.resolve(), writes_hash, total, fresh
        )
        for rate, (path, arr, digest) in variants.items()
    }


def host_metrics(path, trace, destination):
    with path.open() as stream:
        require(tuple(stream.readline().strip().split(',')) == IO_FIELDS, 'Host CSV header')
        host = np.loadtxt(stream, delimiter=',', dtype='int64', ndmin=2)
    host = host[host[:, 1].argsort()]
    n = len(trace)
    require(
        len(host) == n
        and np.array_equal(host[:, 1], np.arange(1, n + 1))
        and np.all(host[:, 0] == 0)
        and np.array_equal(host[:, 2], trace[:, 4])
        and np.array_equal(host[:, 3], trace[:, 0])
        and np.array_equal(host[:, 6], trace[:, 3] * 512)
        and np.all((host[:, 3] <= host[:, 4]) & (host[:, 4] <= host[:, 5])),
        'Host issue/completion accounting mismatch',
    )
    latency = host[:, 5] - host[:, 3]
    reads = host[:, 2] == 1
    require(reads.any(), 'At least one host read is required for the primary metrics')
    read_ns = latency[reads]
    with gzip.open(destination / 'read_latency_ns.npy.gz', 'wb', compresslevel=1) as stream:
        np.save(stream, read_ns, allow_pickle=False)
    out = {
        'host_requests': n,
        'host_reads': int(reads.sum()),
        'posted_sha256': hashlib.sha256(host[:, [0, 1, 2, 3, 6]].copy()).hexdigest(),
        'timing_sha256': hashlib.sha256(host).hexdigest(),
        'over_200us': int((read_ns > 200000).sum()),
    }
    for start, prefix in ((0, ''), (5000, 'trim_')):
        rows = host[start:]
        read_us = latency[start:][reads[start:]] / 1000
        if len(read_us):
            q99, q999 = np.quantile(read_us, [0.99, 0.999])
            out[prefix + 'mean_us'] = float(read_us.mean())
            out[prefix + 'p99_us'] = float(q99)
            out[prefix + 'p999_us'] = float(q999)
        else:
            for metric in ('mean_us', 'p99_us', 'p999_us'):
                out[prefix + metric] = None
        duration = int(rows[:, 5].max() - rows[0, 3]) if len(rows) else 0
        out[prefix + 'iops'] = len(rows) * 1e9 / duration if duration else None
        out[prefix + 'mib_s'] = int(rows[:, 6].sum()) * 1e9 / (duration * 2**20) if duration else None
    return out


def run_single(trace, output, scratch, hashes, profile, policy, seed, mode, timeout):
    key = {
        'profile': profile,
        'trace': trace.name,
        'rate': trace.rate,
        'threshold_name': policy,
        'threshold': THRESHOLDS[policy],
        'seed': seed,
        'mode': mode,
    }
    signature = {
        **hashes,
        'trace': trace.trace_hash,
        'first_writes': trace.writes_hash if profile == 'resident' else '',
        'params': key,
    }
    folder = output / 'runs' / profile
    folder.mkdir(parents=True, exist_ok=True)
    label = f'{trace.name}-{trace.rate}-{policy}-{seed}-{mode}'
    final = folder / label
    with locked(folder / ('.' + label + '.lock')):
        if final.exists():
            prior = json.loads((final / 'metrics.json').read_text())
            require(prior['inputs'] == signature, f'{final}: input signature changed')
            return final
        with tempfile.TemporaryDirectory(dir=scratch, prefix='mqsim-') as temp:
            work = Path(temp)
            # A fixed local filename makes the XML independent of the installation path.
            (work / 'input.trace').symlink_to(trace.path)
            workload = ET.parse(WORKLOAD)
            workload.find('.//Total_requests_to_server').text = str(len(trace.data))
            workload.write(work / 'workload.xml', encoding='utf-8', xml_declaration=True)
            env = {k: v for k, v in os.environ.items() if not k.startswith('NAND_')}
            env.update(
                NAND_VALID_PREFILL='1',
                NAND_RETRY_TABLE=str(TABLE),
                NAND_RETRY_MODE=mode,
                NAND_RETRY_SEED=str(seed),
                NAND_RETRY_THRESHOLD=str(THRESHOLDS[policy]),
                NAND_RETRY_SERIAL_NS='90000',
                NAND_RETRY_PREP_NS='5000',
                NAND_RETRY_SAVING_NS='41000',
                NAND_RETRY_SUMMARY='retry.csv',
                NAND_HOST_IO='host.csv',
            )
            if profile == 'resident':
                env.update(NAND_RETRY_PROFILE='resident', NAND_FIRST_WRITES=str(trace.writes_path))
            start = time.monotonic()
            with (work / 'mqsim.log').open('w') as log:
                result = subprocess.run(
                    [str(BINARY), '-i', str(DEVICE), '-w', 'workload.xml'],
                    env=env,
                    check=False,
                    cwd=work,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    timeout=timeout,
                )
            if result.returncode:
                raise RuntimeError(
                    f'{label}: MQSim exit {result.returncode}: ' + (work / 'mqsim.log').read_text()[-1800:]
                )
            sim_time = time.monotonic() - start
            (report_path,) = work.glob('w_*.xml')
            report = ET.parse(report_path)
            (stats,) = records(work / 'retry.csv')
            stats = {k: int(v) for k, v in stats.items()}
            cells = records(work / 'retry.csv.cells.csv')
            for k in ('reads', 'prepared', 'false_positive', 'false_negative', 'retry_events'):
                require(sum(int(row[k]) for row in cells) == stats[k], f'{label}: {k}')
            fresh = trace.fresh_pages if profile == 'resident' else 0
            require(
                stats['fresh_excluded'] == fresh and stats['reads'] + fresh == trace.total_pages,
                f'{label}: independently reconstructed NAND reads / fresh reads',
            )
            with tempfile.TemporaryDirectory(dir=folder, prefix='.' + label + '-') as staging:
                stage = Path(staging) / label
                stage.mkdir()
                metrics = host_metrics(work / 'host.csv', trace.data, stage)
                reads, n = metrics['host_reads'], metrics['host_requests']
                for tag, expected in [
                    ('Sys_Total_Generate_Requests', n),
                    ('Sys_Total_Serviced_Requests', n),
                    ('Total_Serviced_Read_Requests', reads),
                    ('Total_Serviced_Write_Requests', n - reads),
                    ('online_read_count', 0),
                ]:
                    require(int(report.find('.//' + tag).text) == expected, f'{label}: {tag}')
                attrs = report.find('.//SSDDevice.FTL').attrib
                metrics.update({k: int(attrs[k]) for k in COUNTERS})
                metrics.update(stats, **key, inputs=signature, mqsim_wall_s=sim_time)
                for filename in (
                    'workload.xml',
                    report_path.name,
                    'retry.csv',
                    'retry.csv.cells.csv',
                    'mqsim.log',
                ):
                    shutil.copy2(work / filename, stage / filename)
                (stage / 'metrics.json').write_text(json.dumps(metrics, indent=2, allow_nan=False) + '\n')
                stage.rename(final)
    return final


def pair(full_dir, reduced_dir, table):
    branches = [json.loads((p / 'metrics.json').read_text()) for p in (full_dir, reduced_dir)]
    full, reduced = branches
    common = ('trace', 'rate', 'profile', 'threshold_name', 'threshold', 'seed')
    for key in (
        *common,
        'host_requests',
        'host_reads',
        'posted_sha256',
        'reads',
        'retry_events',
        'page_keys_xor',
        'retry_keys_xor',
        'fresh_excluded',
        'fresh_keys_xor',
    ):
        require(full[key] == reduced[key], f'{full_dir}: branch mismatch {key}')
    require(
        all(full['inputs'][k] == reduced['inputs'][k] for k in full['inputs'] if k != 'params'),
        f'{full_dir}: mismatched inputs',
    )
    fc, rc = [records(p / 'retry.csv.cells.csv') for p in (full_dir, reduced_dir)]
    require(len(fc) == len(rc) == len(table) == 20, 'Expected 20 cells per table')
    threshold = full['threshold']
    page_delta_ns = 0
    for f, r, t in zip(fc, rc, table):
        count = int(f['reads'])
        require(
            all(f[k] == r[k] == t[k] for k in ('pe', 'retention_months'))
            and f['reads'] == r['reads']
            and f['retry_events'] == r['retry_events']
            and float(f['controller']) == float(f['full']) == float(r['full']) == float(t['full'])
            and float(r['controller']) == float(t['reduced']),
            f'{full_dir}: per-cell identity',
        )
        act = float(t['full']) >= threshold
        reconstructed = float(t['reduced']) >= threshold
        # Check the page cost separately from the host timing and scheduling.
        page_delta_ns += (int(reconstructed) - int(act)) * (5000 * count - 41000 * int(f['retry_events']))
        require(
            int(f['prepared']) == count * act
            and int(r['prepared']) == count * reconstructed
            and int(r['false_positive']) == count * (reconstructed and not act)
            and int(r['false_negative']) == count * (act and not reconstructed),
            f'{full_dir}: per-cell decisions',
        )
    require(
        reduced['extra_page_ns'] - full['extra_page_ns'] == page_delta_ns,
        f'{full_dir}: page cost does not match the measured decisions',
    )
    fp, fn = reduced['false_positive'], reduced['false_negative']
    same = full['timing_sha256'] == reduced['timing_sha256']
    require(
        full['false_positive'] == full['false_negative'] == 0 and (fp + fn > 0 or same),
        f'{full_dir}: identical actions must give identical timings',
    )
    result = {k: full[k] for k in common}
    result.update(
        decision_table(table, threshold),
        host_reads=full['host_reads'],
        host_requests=full['host_requests'],
        nand_reads=full['reads'],
        fresh_excluded=full['fresh_excluded'],
        retry_events=full['retry_events'],
        false_positive=fp,
        false_negative=fn,
        mismatch_pct=100 * (fp + fn) / full['reads'] if full['reads'] else None,
        exact_host_log_match=same,
        full_prepared=full['prepared'],
        reduced_prepared=reduced['prepared'],
        full_extra_die_ms=full['extra_die_ns'] / 1e6,
        reduced_extra_die_ms=reduced['extra_die_ns'] / 1e6,
        full_over_200us=full['over_200us'],
        reduced_over_200us=reduced['over_200us'],
    )
    for k in PAIR_METRICS:
        f, r = full[k], reduced[k]
        result['full_' + k], result['reduced_' + k] = f, r
        result[k + '_delta_pct'] = 100 * (r / f - 1) if f and r is not None else None
    result['small_change'] = max(abs(result[k]) for k in ('mean_us_delta_pct', 'p99_us_delta_pct')) < 5
    return result


def aggregate(output):
    result = output / 'results'
    result.mkdir(parents=True, exist_ok=True)
    table = records(TABLE)
    with locked(result / '.collect.lock'):
        pairs, runs = [], []
        for f in sorted((output / 'runs').glob('*/*-full/metrics.json')):
            full_dir = f.parent
            r = full_dir.with_name(full_dir.name[:-4] + 'reduced')
            if not (r / 'metrics.json').is_file():
                continue
            pairs.append(pair(full_dir, r, table))
            for dest in (full_dir, r):
                row = json.loads((dest / 'metrics.json').read_text())
                del row['inputs']
                runs.append(row)
        if not pairs:
            return 0
        for name, rows in (('paired', pairs), ('runs', runs)):
            tmp = result / (name + '.csv.tmp')
            save_csv(tmp, rows)
            os.replace(tmp, result / (name + '.csv'))
        return len(pairs)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument('--demo', action='store_true', help='run the bundled synthetic example')
    mode.add_argument('--traces', nargs='+', help='one or more trace IDs from trace/manifest.json')
    mode.add_argument(
        '--all', action='store_true', help='select all eleven workloads and all factor levels'
    )
    mode.add_argument('--collect-only', action='store_true', help='audit and summarize completed pairs')
    ap.add_argument(
        '--inputs', type=Path, default=ROOT / 'trace/inputs', help='directory of prepared traces'
    )
    ap.add_argument('--output', type=Path, help='output directory, default output/demo or output/study')
    ap.add_argument('--scratch', type=Path, default=Path(tempfile.gettempdir()))
    ap.add_argument('--workers', type=int, default=1, help='simultaneous MQSim processes')
    ap.add_argument('--profiles', nargs='+', choices=PROFILES)
    ap.add_argument('--rates', nargs='+', choices=RATES)
    ap.add_argument('--seeds', nargs='+', type=int, choices=SEEDS)
    ap.add_argument('--thresholds', nargs='+', choices=THRESHOLDS)
    ap.add_argument('--timeout', type=int, default=1800, help='seconds per simulator invocation')
    args = ap.parse_args()
    out = (args.output or ROOT / ('output/demo' if args.demo else 'output/study')).resolve()
    if args.collect_only:
        if not (out / 'runs').is_dir():
            ap.error(f'No runs in {out}')
        print('Audited pairs:', aggregate(out))
        return
    if args.workers < 1 or args.timeout < 1:
        ap.error('Choose positive --workers and --timeout values.')
    if not os.access(BINARY, os.X_OK):
        ap.error('Build the simulator first with make -C code/MQSim')
    if args.demo and args.rates and '40k' in args.rates:
        ap.error('The demo has only a native-rate trace.')
    inputs = ROOT / 'trace/demo' if args.demo else args.inputs.resolve()
    manifest = (inputs if args.demo else ROOT / 'trace') / 'manifest.json'
    info = json.loads(manifest.read_text())['sources']
    names = list(dict.fromkeys(args.traces or info))
    rates = args.rates or (RATES if args.all else ['native'])
    profiles = args.profiles or (PROFILES if args.all else ['resident'])
    seeds = args.seeds or (SEEDS if args.all else [17])
    policies = args.thresholds or (list(THRESHOLDS) if args.all else ['030'])
    for name in names:
        if name not in info:
            ap.error(f'Unknown trace {name}. Available IDs: {", ".join(info)}')
        for rate in rates:
            path = inputs / info[name]['variants'][rate]['file']
            if not path.is_file():
                ap.error(
                    f'Missing {path}. Prepare the traces as described in trace/README.md or run --demo.'
                )
    args.scratch.mkdir(parents=True, exist_ok=True)
    hashes = {
        k: sha256(path)
        for k, path in {
            'binary': BINARY,
            'device': DEVICE,
            'table': TABLE,
            'workload_template': WORKLOAD,
            'runner': Path(__file__),
        }.items()
    }
    table = records(TABLE)
    require(len(table) == 20 and sum(int(t['fit']) for t in table) == 10, 'Expected a 10/20 retry table')
    jobs = list(dict.fromkeys(itertools.product(policies, seeds, profiles, rates)))

    def run_pair(job, variants):
        policy, seed, profile, rate = job
        dirs = [
            run_single(
                variants[rate], out, args.scratch, hashes, profile, policy, seed, branch, args.timeout
            )
            for branch in MODES
        ]
        pair(*dirs, table)

    start = time.monotonic()
    # Release each workload before loading the next. Each worker executes the
    # two branches of one pair sequentially, using the same request array.
    for name in names:
        variants = prepare_trace(name, info[name], inputs, out, rates)
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            todo = [executor.submit(run_pair, job, variants) for job in jobs]
            try:
                for n, future in enumerate(as_completed(todo), 1):
                    future.result()
                    if n == 1 or n % 10 == 0 or n == len(jobs):
                        print(
                            f'{name}: checked {n}/{len(jobs)} pairs, elapsed {time.monotonic() - start:.1f} s',
                            flush=True,
                        )
            except BaseException:
                for future in todo:
                    future.cancel()
                raise
        del variants
    print('Audited pairs on disk:', aggregate(out))
    print('Paired results:', out / 'results/paired.csv')


if __name__ == '__main__':
    main()
