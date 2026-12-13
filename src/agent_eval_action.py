"""Compare two matched evaluation runs. Python 3.12, standard library only."""
import argparse
import html
import json
import math
import os
import sys
from fractions import Fraction
from pathlib import Path


def load(path):
    text = Path(path).read_text(encoding='utf-8-sig')
    try:
        rows = json.loads(text)
    except json.JSONDecodeError:
        rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    if isinstance(rows, dict):
        rows = rows.get('results', rows.get('trajectories', [rows]))
    if not isinstance(rows, list) or not rows:
        raise ValueError('expected a nonempty run')
    cases = {}
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError(f'row {i}: expected object')
        key = row.get('case_id')
        if not isinstance(key, str) or not key.strip() or key in cases:
            raise ValueError(f'row {i}: missing, invalid or duplicate case_id')
        if not isinstance(row.get('passed'), bool):
            raise ValueError(f'row {i}: expected boolean passed')
        for field in ('cost_usd', 'latency_ms', 'tokens'):
            value = row.get(field)
            if (type(value) not in (int, float) or not math.isfinite(value)
                    or value < 0 or (field == 'tokens' and type(value) != int)):
                raise ValueError(f'row {i}: invalid {field}')
        cases[key] = row
    return cases


def metrics(cases):
    n = len(cases)
    costs = sum(Fraction(str(r['cost_usd'])) for r in cases.values())
    times = sorted(r['latency_ms'] for r in cases.values())
    passed = sum(r['passed'] for r in cases.values())
    return dict(count=n, passed=passed, pass_rate=Fraction(passed, n),
                total_cost_usd=costs, mean_cost_usd=costs / n,
                tokens=sum(r['tokens'] for r in cases.values()),
                p50_latency_ms=times[(50*n-1)//100], p95_latency_ms=times[(95*n-1)//100])


def percent(old, new):
    if not old:
        return None if new else 0
    return (new - old) * 100 / old


def compare(before, after, drop=0, increase=15, latency=0):
    if before.keys() != after.keys():
        raise ValueError('case_id sets differ; evaluate both versions on the same cases')
    a, b = metrics(before), metrics(after)
    delta = b['pass_rate'] - a['pass_rate']
    cost = percent(a['total_cost_usd'], b['total_cost_usd'])
    mean = percent(a['mean_cost_usd'], b['mean_cost_usd'])
    regressions = sorted(k for k in before if before[k]['passed'] and not after[k]['passed'])
    violations = []
    if -delta > drop:
        violations.append('Pass-rate drop exceeds limit')
    if cost is None or cost > increase:
        violations.append('Total cost increase exceeds budget')
    if latency and Fraction(str(b['p95_latency_ms'])) > latency:
        violations.append('Candidate p95 exceeds latency limit')
    return dict(status='fail' if violations else 'pass', baseline=a, candidate=b,
                pass_rate_delta=delta, cost_delta_pct=cost, mean_cost_delta_pct=mean,
                regressions=regressions, violations=violations,
                limits=dict(max_pass_rate_drop=drop, max_cost_increase_pct=increase,
                            max_p95_latency_ms=latency))


def summary(report):
    a, b = report['baseline'], report['candidate']
    cost = report['cost_delta_pct']
    change = 'unbounded' if cost is None else f'{float(cost):+.2f}%'
    lines = [f"## AgentEval — {report['status'].upper()}", '',
             '| Metric | Baseline | Candidate | Change |', '|:---|---:|---:|---:|',
             f"| Pass rate | {float(a['pass_rate']):.2%} | {float(b['pass_rate']):.2%} | {float(report['pass_rate_delta'])*100:+.2f} pp |"]
    for label, key in [('Total cost', 'total_cost_usd'), ('Mean cost', 'mean_cost_usd')]:
        lines.append(f'| {label} | ${float(a[key]):.6f} | ${float(b[key]):.6f} | {change} |')
    for label, key in [('p50 (ms)', 'p50_latency_ms'), ('p95 (ms)', 'p95_latency_ms'), ('Tokens', 'tokens')]:
        lines.append(f'| {label} | {a[key]} | {b[key]} | {b[key]-a[key]:+} |')
    if report['violations']:
        lines.extend(['', '**Gate failures**', '', *('- ' + v for v in report['violations'])])
    ids = report['regressions']
    lines.extend(['', f'**Regressions ({len(ids)})**', ''])
    for key in ids[:100]:
        safe = html.escape(json.dumps(key[:200], ensure_ascii=True)[1:-1])
        lines.append('- <code>' + safe.replace('`', '&#96;') + '</code>')
    if len(ids) > 100:
        lines.append('- See the JSON report for the remaining cases.')
    if not ids:
        lines.append('None')
    return '\n'.join(lines) + '\n'


def emit(name, text):
    if path := os.getenv(name):
        with open(path, 'a', encoding='utf-8') as stream:
            stream.write(text)


def limit(value):
    try:
        if not math.isfinite(float(value)) or Fraction(value) < 0:
            raise ValueError
        return Fraction(value)
    except (ValueError, OverflowError):
        raise argparse.ArgumentTypeError('expected a nonnegative finite number') from None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline')
    parser.add_argument('candidate')
    parser.add_argument('--max-pass-rate-drop', type=limit, default=0)
    parser.add_argument('--max-cost-increase-pct', type=limit, default=15)
    parser.add_argument('--max-p95-latency-ms', type=limit, default=0)
    parser.add_argument('--fail-on-regression', type=str.lower, choices=['true', 'false'], default='true')
    args = parser.parse_args(argv)
    if args.max_pass_rate_drop > 1:
        parser.error('max-pass-rate-drop must be between 0 and 1')
    try:
        report = compare(load(args.baseline), load(args.candidate), args.max_pass_rate_drop,
                         args.max_cost_increase_pct, args.max_p95_latency_ms)
        path = Path('agent-eval-report.json')
        data = json.dumps(report, default=float, allow_nan=False, indent=2)
        path.write_text(data + '\n', encoding='utf-8')
        markdown = summary(report)
        emit('GITHUB_STEP_SUMMARY', markdown)
        outputs = {'status': report['status'], 'pass-rate-delta': float(report['pass_rate_delta']),
                   'cost-delta-pct': 'unbounded' if report['cost_delta_pct'] is None else float(report['cost_delta_pct']),
                   'p95-latency-ms': report['candidate']['p95_latency_ms'], 'report-path': str(path)}
        emit('GITHUB_OUTPUT', ''.join(f'{k}={v}\n' for k, v in outputs.items()))
        print(markdown)
        return int(report['status'] == 'fail' and args.fail_on_regression == 'true')
    except (ValueError, OSError, OverflowError, RecursionError) as exc:
        print(f'AgentEval error: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
