# AgentEval CI

[![CI](https://github.com/rxlee123/agent-eval-action/actions/workflows/ci.yml/badge.svg)](https://github.com/rxlee123/agent-eval-action/actions/workflows/ci.yml) [![Release](https://img.shields.io/github/v/release/rxlee123/agent-eval-action)](https://github.com/rxlee123/agent-eval-action/releases/tag/v1.0.0) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Compare two recorded AI agent runs before merging a change. Catch pass-rate drops, cost increases and slow tail latency without calling a model. The evaluator uses only the Python 3.12 standard library. No API keys or PR write permissions required.

## Try it locally

From this repository, run:

```sh
python3 src/agent_eval_action.py examples/baseline.json examples/candidate.json --fail-on-regression=false
```

The candidate deliberately fails the refund case and costs 30% more. Advisory mode prints the failure and writes `agent-eval-report.json` without failing the command. Remove the flag for a blocking check.

## GitHub Actions

Estimate sample size, CI cost and parallel runtime with the [Agent Eval Power Calculator](https://gist.github.com/rxlee123/4bc55aa1eb02680cf772154713ea29e0) before scheduling runs.

Prefer a browser? Try the [AI Agent Eval Sample-Size & CI Cost Planner](https://rxlee123.github.io/tools/agent-eval-suite-planner.html).

Save as `.github/workflows/agent-eval.yml`. Commit your two evaluation files at the paths below, or generate them in an earlier step. The composite action sets up Python 3.12.

```yaml
name: Agent evaluation
on: [pull_request, push]
permissions:
  contents: read
jobs:
  compare:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v6
      - uses: rxlee123/agent-eval-action@v1
        id: eval
        with:
          baseline-file: evals/baseline.json
          candidate-file: evals/candidate.jsonl
          max-pass-rate-drop: '0.0'
          max-cost-increase-pct: '15.0'
          max-p95-latency-ms: '0'
          fail-on-regression: 'true'
      - uses: actions/upload-artifact@v4
        if: ${{ always() && steps.eval.outputs.report-path != '' }}
        with:
          name: agent-eval-report
          path: ${{ steps.eval.outputs.report-path }}
```

## Run format

Use a JSON array, an object with a `results` or `trajectories` array, or JSONL with one result per line:

```json
{"case_id":"refund","passed":true,"cost_usd":0.03,"latency_ms":800,"tokens":900,"tool_calls":2}
```

Both runs must contain the same nonempty set of unique string IDs. `passed` is boolean; cost and latency are finite nonnegative numbers; tokens is a nonnegative integer. `tool_calls` and other metadata are optional and ignored. Case IDs appear in the report and job summary, so use non-sensitive labels.

## Gate rules and outputs

The workflow shows the defaults. Equality passes; only values beyond a limit fail.

- `max-pass-rate-drop` is an absolute fraction: `0.02` allows two percentage points. `pass-rate-delta` is candidate minus baseline. Passing cases that now fail are listed even when other improvements offset them; only the aggregate drop gates the rate.
- `max-cost-increase-pct` applies to total spend. `cost-delta-pct` is the relative change in percent. From zero to zero the change is zero; from zero to positive it is `unbounded` (`null` in JSON) and fails. Mean and total percentage changes coincide for matched runs.
- `max-p95-latency-ms` caps the candidate's `p95-latency-ms`; zero disables this check. Both percentiles use nearest rank.
- `status` is `pass` or `fail` even when `fail-on-regression` is `false`. Exit codes: 0 accepted or advisory, 1 blocked, 2 invalid input or I/O error. Invalid data always fails.
- `report-path` points to `agent-eval-report.json` in the workspace. Each comparison replaces this file. It includes both metric sets, deltas, limits, violations and all regressed IDs.

## Example job summary

### AgentEval — FAIL

| Metric | Baseline | Candidate | Change |
|:---|---:|---:|---:|
| Pass rate | 100.00% | 50.00% | -50.00 pp |
| Total cost | $0.040000 | $0.052000 | +30.00% |
| Mean cost | $0.020000 | $0.026000 | +30.00% |
| p50 (ms) | 120 | 100 | -20 |
| p95 (ms) | 800 | 950 | +150 |
| Tokens | 1300 | 1550 | +250 |

**Gate failures**

- Pass-rate drop exceeds limit
- Total cost increase exceeds budget

**Regressions (1)**

- `refund`

## Development and license

Install `pytest` in a virtual environment and run `python -m pytest -q`. The action and examples are [MIT licensed](LICENSE).

## Optional resources

If you need help building the evaluations themselves, these separate paid resources are available:

- [AgentEval CI Pro Kit — $19](https://rxlee3.gumroad.com/l/zslfej): 40-scenario benchmark, trajectory graders and CI templates.
- [RannyX Complete 5-in-1 AI Agent & MCP Engineering Suite — $39](https://rxlee3.gumroad.com/l/qklfjg): 521 tests; saves $52 compared with buying separately.
- [7-in-1 All-Access Suite — $49](https://rxlee3.gumroad.com/l/memccg): saves $80 compared with buying all seven kits separately.

## Related RannyX Actions & Engineering Guides

- Sibling Actions: [LLM Cost Gate](https://github.com/rxlee123/llm-cost-gate-action) · [RAG Eval Gate](https://github.com/rxlee123/rag-eval-action) · [MCP Contract Lint](https://github.com/rxlee123/mcp-contract-lint-action)
- Engineering guides: [rxlee123.github.io/#guides](https://rxlee123.github.io/#guides)
- All CI gates: [rxlee123.github.io/#actions](https://rxlee123.github.io/#actions)

## RannyX tools, servers & services

Try [Agent & Prompt Eval Diff](https://rxlee123.github.io/tools/agent-eval-diff.html) or browse the [full seven-tool directory](https://rxlee123.github.io/tools/) — free browser tools with no CDN dependencies.

Related live Official MCP Registry / GHCR Docker servers: [agent-ci-mcp-server](https://github.com/rxlee123/agent-ci-mcp-server) (`io.github.rxlee123/agent-ci-mcp-server`, `ghcr.io/rxlee123/agent-ci-mcp-server`), [mcp-guard-mcp-server](https://github.com/rxlee123/mcp-guard-mcp-server) (`io.github.rxlee123/mcp-guard-mcp-server`, `ghcr.io/rxlee123/mcp-guard-mcp-server`), and [rag-eval-mcp-server](https://github.com/rxlee123/rag-eval-mcp-server) (`io.github.rxlee123/rag-eval-mcp-server`, `ghcr.io/rxlee123/rag-eval-mcp-server`).

[RannyX Engineering Studio fixed-scope services](https://rxlee123.github.io/#services) · [AgentEval CI Pro Kit ($19)](https://rxlee3.gumroad.com/l/zslfej) · [Complete 5-in-1 Suite ($39)](https://rxlee3.gumroad.com/l/qklfjg).

<!-- RannyX ecosystem links -->
