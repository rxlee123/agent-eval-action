import json
from fractions import Fraction
from pathlib import Path

import pytest

from src.agent_eval_action import compare, load, main, metrics, summary

ROW = dict(case_id='x', passed=True, cost_usd=1, tokens=5, latency_ms=100)
BASE = {'x': ROW}
EXAMPLES = Path(__file__).resolve().parents[1] / 'examples'
ARGS = [str(EXAMPLES / f'{name}.json') for name in ('baseline', 'candidate')]


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for key in ['GITHUB_OUTPUT', 'GITHUB_STEP_SUMMARY']:
        monkeypatch.setenv(key, str(tmp_path / key))


def parse(value):
    Path('run').write_text(json.dumps(value))
    return load('run')


@pytest.mark.parametrize('data', [ROW, [ROW], {'results': [ROW]}, {'trajectories': [ROW]}])
def test_formats(data):
    assert parse(data) == BASE


def test_jsonl():
    second = dict(ROW, case_id='y', tool_calls=[{'name': 'lookup'}])
    Path('run').write_text('\ufeff' + json.dumps(ROW) + '\n\n' + json.dumps(second))
    assert load('run') == {'x': ROW, 'y': second}


@pytest.mark.parametrize('data', [[], [None], [ROW, ROW], {}, None, 1, 'text', {'results': {}}])
def test_bad_shape(data):
    with pytest.raises(ValueError):
        parse(data)


@pytest.mark.parametrize('key', list(ROW))
def test_required(key):
    with pytest.raises(ValueError):
        parse({k: v for k, v in ROW.items() if k != key})


@pytest.mark.parametrize('key,value', [('passed', 1), ('passed', 'false'), ('case_id', ' '),
                                       ('case_id', 1), ('tokens', 1.5)])
def test_types(key, value):
    with pytest.raises(ValueError):
        parse(dict(ROW, **{key: value}))


@pytest.mark.parametrize('key', ['cost_usd', 'latency_ms', 'tokens'])
@pytest.mark.parametrize('value', [-1, '2', False, None, float('nan'), float('inf')])
def test_invalid_number(key, value):
    with pytest.raises(ValueError):
        parse(dict(ROW, **{key: value}))


@pytest.mark.parametrize('n,p50,p95', [(1, 1, 1), (2, 1, 2), (19, 10, 19), (20, 10, 19), (100, 50, 95)])
def test_nearest_rank(n, p50, p95):
    data = metrics({i: dict(ROW, latency_ms=i) for i in range(n, 0, -1)})
    assert (data['p50_latency_ms'], data['p95_latency_ms']) == (p50, p95)
    assert data['tokens'] == n * 5


def test_examples():
    r = compare(*map(load, ARGS))
    assert r['baseline']['pass_rate'] == 1
    assert r['candidate']['pass_rate'] == Fraction(1, 2)
    assert r['pass_rate_delta'] == -0.5
    assert r['candidate']['total_cost_usd'] == Fraction('0.052')
    assert r['candidate']['mean_cost_usd'] == Fraction('0.026')
    assert r['cost_delta_pct'] == r['mean_cost_delta_pct'] == 30
    assert r['regressions'] == ['refund']
    assert len(r['violations']) == 2


def test_mismatch():
    with pytest.raises(ValueError, match='sets differ'):
        compare(BASE, {'y': ROW})


def test_offsetting_improvement():
    failed = dict(ROW, passed=False)
    r = compare({'x': ROW, 'y': failed}, {'y': ROW, 'x': failed})
    assert r['regressions'] == ['x'] and r['status'] == 'pass'


@pytest.mark.parametrize('old,new,delta,status', [(0, 0, 0, 'pass'), (0, 1, None, 'fail'),
                                                  (1, 0, -100, 'pass'), (1, 1.15, 15, 'pass'),
                                                  (1, 1.16, 16, 'fail')])
def test_budget(old, new, delta, status):
    r = compare({'x': dict(ROW, cost_usd=old)}, {'x': dict(ROW, cost_usd=new)})
    assert (r['cost_delta_pct'], r['status']) == (delta, status)


@pytest.mark.parametrize('limit,status', [(0, 'pass'), (100, 'pass'), (99, 'fail')])
def test_latency(limit, status):
    assert compare(BASE, BASE, latency=limit)['status'] == status


@pytest.mark.parametrize('drop,status', [(0, 'fail'), (0.49, 'fail'), (0.5, 'pass')])
def test_rate_gate(drop, status):
    assert compare(*map(load, ARGS), drop=drop, increase=30)['status'] == status


@pytest.mark.parametrize('mode,code', [('true', 1), ('false', 0), ('FALSE', 0)])
def test_outputs(mode, code):
    Path('GITHUB_STEP_SUMMARY').write_text('Existing\n')
    assert main(ARGS + ['--fail-on-regression', mode]) == code
    outputs = dict(line.split('=', 1) for line in Path('GITHUB_OUTPUT').read_text().splitlines())
    assert outputs == {'status': 'fail', 'pass-rate-delta': '-0.5', 'cost-delta-pct': '30.0',
                       'p95-latency-ms': '950', 'report-path': 'agent-eval-report.json'}
    assert json.loads(Path(outputs['report-path']).read_text())['regressions'] == ['refund']
    text = Path('GITHUB_STEP_SUMMARY').read_text()
    assert text.startswith('Existing\n## AgentEval — FAIL')
    assert 'refund' in text and '+30.00%' in text


def test_offline(monkeypatch):
    monkeypatch.delenv('GITHUB_OUTPUT')
    monkeypatch.delenv('GITHUB_STEP_SUMMARY')
    assert main([ARGS[0]] * 2) == 0
    assert json.loads(Path('agent-eval-report.json').read_text())['status'] == 'pass'


def test_escape():
    key = '</code>\n# heading'
    text = summary(compare({key: ROW}, {key: dict(ROW, passed=False)}))
    assert '&lt;/code&gt;' in text and '\n# heading' not in text


@pytest.mark.parametrize('text', [None, '', '[]', '{', 'bad\njson'])
def test_invalid_input_always_errors(text):
    if text is not None:
        Path('bad').write_text(text)
    assert main(['bad', ARGS[1], '--fail-on-regression=false']) == 2
    assert not Path('GITHUB_OUTPUT').exists()


@pytest.mark.parametrize('option', ['--max-pass-rate-drop=1.1', '--max-pass-rate-drop=-1',
                                    '--max-cost-increase-pct=NaN', '--max-p95-latency-ms=inf',
                                    '--fail-on-regression=no'])
def test_bad_option(option):
    with pytest.raises(SystemExit) as error:
        main(ARGS + [option])
    assert error.value.code == 2
