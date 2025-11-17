"""
Simple load-testing and scalability plotting script.

This script issues HTTP requests to the target endpoint at different concurrency
levels and plots throughput and latency metrics.

Requirements:
    pip install requests matplotlib

Usage examples:
    # run quick test with default target
    python load_test.py

    # test a specific URL
    python load_test.py --url http://localhost:7071/api/sensor/read?all=1

    # change concurrency levels and total requests per level
    python load_test.py --concurrency 1 5 10 20 --requests 200

Interval mode (new):
    If you pass --interval N (N > 0) the script will run a sequence of
    sub-tests for each concurrency level with total requests equal to
    R, R-N, R-2*N, ... down to the last positive value. All runs are
    recorded in the single CSV output and, when --interval>0, interval-aware
    plots are written instead of the default concurrency-based plots.

    Example:
        # run tests for concurrency 1,5,10 with decreasing totals 200,180,160,...
        python load_test.py --concurrency 1 5 10 --requests 200 --interval 20 --out-prefix test_interval

Outputs:
    If --interval is not set (default 0):
        - {out_prefix}_throughput.png (throughput vs concurrency)
        - {out_prefix}_latency.png (avg latency vs concurrency)

    If --interval > 0:
        - {out_prefix}_throughput_by_requests.png (throughput vs total requests; one line per concurrency)
        - {out_prefix}_latency_by_requests.png (avg latency vs total requests; one line per concurrency)
        - {out_prefix}.csv (CSV with one row per sub-test: concurrency, total_requests, throughput, latencies...)

Note: This is a simple client-side load tester for development use. For more
robust load testing use tools like locust, vegeta, k6 or wrk.
"""

import argparse
import csv
import statistics
import time
import os
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
import matplotlib.pyplot as plt


def worker(url, timeout=10, session=None):
    """Send one GET request and return latency (seconds) and status code.

    If a `session` is provided it will be used for the request (enables keep-alive).
    """
    start = time.perf_counter()
    try:
        if session is not None:
            r = session.get(url, timeout=timeout)
        else:
            r = requests.get(url, timeout=timeout)
        elapsed = time.perf_counter() - start
        return elapsed, r.status_code
    except Exception:
        elapsed = time.perf_counter() - start
        return elapsed, None


def run_load(url, concurrency, total_requests, timeout=10, keepalive=False, details=False):
    """Run load with given concurrency and total requests.

    Returns aggregated metrics dictionary.
    """
    latencies = []
    successes = 0
    failures = 0
    details_list = []  # collect per-request details if requested

    start_time = time.perf_counter()
    # We'll kick off tasks in batches limited by concurrency
    session = None
    if keepalive:
        session = requests.Session()

    with ThreadPoolExecutor(max_workers=concurrency) as ex:
        futures = []
        for i in range(total_requests):
            futures.append(ex.submit(worker, url, timeout, session))

        for fut in as_completed(futures):
            elapsed, status = fut.result()
            latencies.append(elapsed)
            if status is not None and 200 <= status < 400:
                successes += 1
            else:
                failures += 1
            if details:
                details_list.append({'latency_ms': round(elapsed * 1000, 2), 'status': status})

    if session is not None:
        try:
            session.close()
        except Exception:
            pass

    total_time = time.perf_counter() - start_time
    throughput = total_requests / total_time if total_time > 0 else 0

    metrics = {
        'concurrency': concurrency,
        'total_requests': total_requests,
        'total_time_s': round(total_time, 4),
        'throughput_rps': round(throughput, 2),
        'successes': successes,
        'failures': failures,
        'avg_latency_ms': round(statistics.mean(latencies) * 1000, 2) if latencies else None,
        'p50_ms': round(statistics.median(latencies) * 1000, 2) if latencies else None,
        'p95_ms': round(statistics.quantiles(latencies, n=20)[18] * 1000, 2) if latencies and len(latencies) >= 20 else (round(max(latencies)*1000,2) if latencies else None),
    }
    if details:
        metrics['details'] = details_list
    return metrics


def plot_results(results, out_prefix='results', interval=0):
    """Plot results.

    If interval>0 results are expected to contain multiple rows per concurrency
    with varying `total_requests`. In that case we plot throughput/latency vs
    total_requests with one line per concurrency. Otherwise we fall back to
    concurrency-based plots.
    """
    if interval and interval > 0:
        # build mapping: concurrency -> list of (total_requests, throughput, avg_latency)
        from collections import defaultdict
        series = defaultdict(list)
        req_values = set()
        for r in results:
            series[r['concurrency']].append((r['total_requests'], r['throughput_rps'], r['avg_latency_ms']))
            req_values.add(r['total_requests'])

        req_list = sorted(req_values)

        # Throughput vs total_requests (one line per concurrency)
        plt.figure(figsize=(9,5))
        for c, vals in sorted(series.items()):
            vals_sorted = sorted(vals, key=lambda x: x[0])
            x = [v[0] for v in vals_sorted]
            y = [v[1] for v in vals_sorted]
            plt.plot(x, y, marker='o', label=f'C={c}')
        plt.title('Throughput (req/sec) vs Total requests (by concurrency)')
        plt.xlabel('Total requests')
        plt.ylabel('Requests/sec')
        plt.grid(True, linestyle='--', alpha=0.4)
        plt.legend()
        plt.savefig(f'{out_prefix}_throughput_by_requests.png', dpi=150, bbox_inches='tight')

        # Latency vs total_requests
        plt.figure(figsize=(9,5))
        for c, vals in sorted(series.items()):
            vals_sorted = sorted(vals, key=lambda x: x[0])
            x = [v[0] for v in vals_sorted]
            y = [v[2] for v in vals_sorted]
            plt.plot(x, y, marker='o', label=f'C={c}')
        plt.title('Avg latency (ms) vs Total requests (by concurrency)')
        plt.xlabel('Total requests')
        plt.ylabel('Avg latency (ms)')
        plt.grid(True, linestyle='--', alpha=0.4)
        plt.legend()
        plt.savefig(f'{out_prefix}_latency_by_requests.png', dpi=150, bbox_inches='tight')

        print(f'Plots written: {out_prefix}_throughput_by_requests.png, {out_prefix}_latency_by_requests.png')
        return

    # default: plots vs concurrency
    conc = [r['concurrency'] for r in results]
    rps = [r['throughput_rps'] for r in results]
    avg_lat = [r['avg_latency_ms'] for r in results]

    # Throughput plot
    plt.figure(figsize=(8,4))
    plt.plot(conc, rps, marker='o')
    plt.title('Throughput (requests/sec) vs Concurrency')
    plt.xlabel('Concurrency (workers)')
    plt.ylabel('Requests/sec')
    plt.grid(True, linestyle='--', alpha=0.4)
    plt.savefig(f'{out_prefix}_throughput.png', dpi=150, bbox_inches='tight')

    # Latency plot
    plt.figure(figsize=(8,4))
    plt.plot(conc, avg_lat, marker='o', color='orange')
    plt.title('Average Round-trip Latency (ms) vs Concurrency')
    plt.xlabel('Concurrency (workers)')
    plt.ylabel('Average latency (ms)')
    plt.grid(True, linestyle='--', alpha=0.4)
    plt.savefig(f'{out_prefix}_latency.png', dpi=150, bbox_inches='tight')

    print(f'Plots written: {out_prefix}_throughput.png, {out_prefix}_latency.png')


def write_csv(results, path='results.csv'):
    keys = ['concurrency','total_requests','total_time_s','throughput_rps','successes','failures','avg_latency_ms','p50_ms','p95_ms']
    with open(path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in results:
            w.writerow({k: r.get(k) for k in keys})
    print('CSV written:', path)


def main():
    p = argparse.ArgumentParser(description='Simple load tester and graph generator')
    p.add_argument('--url', default='http://localhost:7071/api/sensor/read', help='Target URL to hit')
    p.add_argument('--concurrency', nargs='+', type=int, default=[1,2,5,10], help='List of concurrency levels to test')
    p.add_argument('--requests', type=int, default=100, help='Total requests per concurrency level')
    p.add_argument('--interval', type=int, default=0, help='If >0 run sub-tests at requests = R, R-interval, R-2*interval, ...')
    p.add_argument('--timeout', type=int, default=10, help='Request timeout seconds')
    p.add_argument('--out-prefix', default='results', help='Output prefix for graphs and CSV')
    p.add_argument('--repeat', type=int, default=1, help='Repeat each measurement N times and aggregate medians')
    p.add_argument('--warmup', type=int, default=0, help='Number of warm-up requests to run (not measured) before each measurement')
    p.add_argument('--details', action='store_true', help='Write per-request detail CSV into output/ for debugging outliers')
    p.add_argument('--keepalive', action='store_true', help='Use HTTP keep-alive (requests.Session) during runs')
    args = p.parse_args()

    # ensure output directory exists and route outputs there
    out_dir = os.path.join(os.getcwd(), 'output')
    os.makedirs(out_dir, exist_ok=True)

    results = []
    details_records = []
    for c in args.concurrency:
        if args.interval and args.interval > 0:
            # run a series: R, R-interval, R-2*interval, ... down to >0
            r = args.requests
            while r > 0:
                # warm-up
                if args.warmup and args.warmup > 0:
                    _ = run_load(args.url, concurrency=c, total_requests=args.warmup, timeout=args.timeout, keepalive=args.keepalive, details=False)

                # repeat measured runs
                runs = []
                for run_idx in range(1, args.repeat + 1):
                    print(f'Running concurrency={c}, requests={r} (run {run_idx}/{args.repeat}) ...')
                    m = run_load(args.url, concurrency=c, total_requests=r, timeout=args.timeout, keepalive=args.keepalive, details=args.details)
                    print('  ', m)
                    runs.append(m)
                    # collect per-request details for a combined CSV later
                    if args.details and 'details' in m:
                        for req_idx, rec in enumerate(m['details'], start=1):
                            details_records.append({
                                'concurrency': c,
                                'total_requests': r,
                                'run': run_idx,
                                'request_idx': req_idx,
                                'latency_ms': rec.get('latency_ms'),
                                'status': rec.get('status'),
                            })

                # aggregate repeats (median for throughput & latencies, mean for successes/failures)
                if args.repeat > 1:
                    throughputs = [x['throughput_rps'] for x in runs]
                    avgs = [x['avg_latency_ms'] for x in runs if x.get('avg_latency_ms') is not None]
                    p50s = [x['p50_ms'] for x in runs if x.get('p50_ms') is not None]
                    p95s = [x['p95_ms'] for x in runs if x.get('p95_ms') is not None]
                    total_times = [x['total_time_s'] for x in runs]
                    succ = [x['successes'] for x in runs]
                    fail = [x['failures'] for x in runs]

                    agg = {
                        'concurrency': c,
                        'total_requests': r,
                        'total_time_s': round(statistics.median(total_times), 4),
                        'throughput_rps': round(statistics.median(throughputs), 2),
                        'successes': round(statistics.mean(succ)),
                        'failures': round(statistics.mean(fail)),
                        'avg_latency_ms': round(statistics.median(avgs), 2) if avgs else None,
                        'p50_ms': round(statistics.median(p50s), 2) if p50s else None,
                        'p95_ms': round(statistics.median(p95s), 2) if p95s else None,
                    }
                    results.append(agg)
                else:
                    results.append(runs[0])

                r -= args.interval
        else:
            # warm-up
            if args.warmup and args.warmup > 0:
                _ = run_load(args.url, concurrency=c, total_requests=args.warmup, timeout=args.timeout, keepalive=args.keepalive, details=False)

            runs = []
            for run_idx in range(1, args.repeat + 1):
                print(f'Running concurrency={c}, requests={args.requests} (run {run_idx}/{args.repeat}) ...')
                m = run_load(args.url, concurrency=c, total_requests=args.requests, timeout=args.timeout, keepalive=args.keepalive, details=args.details)
                print('  ', m)
                runs.append(m)
                if args.details and 'details' in m:
                    for req_idx, rec in enumerate(m['details'], start=1):
                        details_records.append({
                            'concurrency': c,
                            'total_requests': args.requests,
                            'run': run_idx,
                            'request_idx': req_idx,
                            'latency_ms': rec.get('latency_ms'),
                            'status': rec.get('status'),
                        })

            if args.repeat > 1:
                throughputs = [x['throughput_rps'] for x in runs]
                avgs = [x['avg_latency_ms'] for x in runs if x.get('avg_latency_ms') is not None]
                p50s = [x['p50_ms'] for x in runs if x.get('p50_ms') is not None]
                p95s = [x['p95_ms'] for x in runs if x.get('p95_ms') is not None]
                total_times = [x['total_time_s'] for x in runs]
                succ = [x['successes'] for x in runs]
                fail = [x['failures'] for x in runs]

                agg = {
                    'concurrency': c,
                    'total_requests': args.requests,
                    'total_time_s': round(statistics.median(total_times), 4),
                    'throughput_rps': round(statistics.median(throughputs), 2),
                    'successes': round(statistics.mean(succ)),
                    'failures': round(statistics.mean(fail)),
                    'avg_latency_ms': round(statistics.median(avgs), 2) if avgs else None,
                    'p50_ms': round(statistics.median(p50s), 2) if p50s else None,
                    'p95_ms': round(statistics.median(p95s), 2) if p95s else None,
                }
                results.append(agg)
            else:
                results.append(runs[0])

    csv_path = os.path.join(out_dir, f'{args.out_prefix}.csv')
    write_csv(results, path=csv_path)

    # if details requested, write a combined per-request CSV for debugging
    if args.details and details_records:
        det_path = os.path.join(out_dir, f'{args.out_prefix}_details.csv')
        dkeys = ['concurrency', 'total_requests', 'run', 'request_idx', 'latency_ms', 'status']
        with open(det_path, 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=dkeys)
            w.writeheader()
            for r in details_records:
                w.writerow(r)
        print('Details CSV written:', det_path)

    # Pass out_prefix as a path inside the output directory so plot files are
    # also written into output/
    plot_results(results, out_prefix=os.path.join(out_dir, args.out_prefix), interval=args.interval)


if __name__ == '__main__':
    main()
