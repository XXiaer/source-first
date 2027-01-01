<p align="center"><img src="docs/assets/source-first.svg" width="84" height="84" alt=""></p>
<h1 align="center">source-first</h1>
<p align="center"><strong>Check assumptions, trace evidence and verify the outcome of an AI agent’s actions.</strong></p>
<p align="center"><a href="README.md">中文</a> · <a href="https://github.com/XXiaer/source-first/releases/tag/v4.2.0-rc.2">Download the preview</a> · <a href="docs/replication.md">Replication results</a> · <a href="LICENSE">MITNC-1.1 (source-available)</a></p>

> **“Export K17 was queued. Did it succeed? How big is the file?”**<br>
> The log confirms that K17 entered the queue. It gives no completion status or size. Check K17 before submitting another export.

This skill asks an agent to identify the premise that could change an answer, check the original record, and answer the parts that the evidence supports. It distinguishes user decisions from assistant suggestions and flags later corrections, stale data and rollbacks. The skill and detailed guides are primarily in Chinese.

## 4.2.0-rc.2 preview

[Download 4.2 RC2](https://github.com/XXiaer/source-first/releases/tag/v4.2.0-rc.2) and choose `source-first-4.2.0-rc.2-delivery.zip` for profile T.

**Try the delivery profile T in an isolated host.** In a [replication with 240 tasks](docs/replication.md), material errors fell from 9 to 3 and complete, correct responses rose from 231 to 237. The gains were concentrated in incomplete records. Only eight answers changed error status, and sensitivity checks varied by grouping.

[Offline comparison](docs/experiment-view.html) · [Prompt T](evals/v42/profiles/delivery.txt) · [Matched trial and model differences](docs/paired-delivery.md)

Use the delivery archive or export its entry and runtime files from this checkout. The following command creates a new `source-first/` outside the repository. It refuses to replace an existing directory.

```sh
python -B extras/export_skill.py ../source-first-trial
```

The root [SKILL.md](SKILL.md) is the shorter N profile. In its [Qwen trial](docs/portable-results.md), errors fell from 184 to 168 out of 320, while complete answers fell from 61 to 51. T also underperformed the native Qwen baseline on those earlier questions. See the [host and tool comparisons](docs/portable-checks.md) and [earlier trial](docs/standalone-results.md).

**One model answers once by default.** The skill asks the agent to give every answer supported by the evidence, identify exactly what remains unknown and check which person, version or date each fact belongs to. Ordinary answers require no script, second model or extra drafting round.

Load only one profile and consult the [workflow](references/workflow.md) as needed. Current facts and actions still require direct evidence. Required approvals and independent checks remain in place for consequential actions.

Try the [96 paired evidence questions](evals/evidence-pairs.md) and [24 field exercises](evals/v42/README.md) to score saved first answers on your host. Previous experiments used [separate reviewers](docs/context-results.md) and [different review budgets](docs/allocation-results.md). Those scores measure a different workflow.

### Optional checks

The [read-only table lookup](references/lookup-rows.md) handles exact matches and missing or conflicting fields in local CSV, TSV and flat JSON files. The [record isolation tool](extras/README.md) checks literal excerpts against specified records. The offline commands below demonstrate a material check, review suggestions, a one-slot ranking and an order calculation.

```sh
python scripts/audit_output.py --level L2 --draft schemas/material-draft.md --materials schemas/materials.json --json
python scripts/prepare_review.py schemas/materials.json --screen --draft schemas/material-draft.md
python scripts/prepare_review.py schemas/screen-reports.json --rank 1
python scripts/audit_output.py --level L2 --draft schemas/order.md --materials schemas/order-materials.json --claims schemas/order-claims.json --json
```

The third command selects the second record for optional review. The final command checks a total of 81 from 4 items at 18 each plus 9 shipping. Payment status requires separate evidence. These commands do not send data or request a model. Mandatory checks still apply.

## Try it

Choose one 4.2 RC2 profile. Keep the integration and core versions aligned.

1. Download [profile T](https://github.com/XXiaer/source-first/releases/download/v4.2.0-rc.2/source-first-4.2.0-rc.2-delivery.zip) or the [shorter core ZIP](https://github.com/XXiaer/source-first/releases/download/v4.2.0-rc.2/source-first-4.2.0-rc.2.zip). Extract its `source-first/` directory into a supported skill location, such as `.agents/skills/`. Keep only one copy active.
2. Start a new session, explicitly select source-first and try the example above. Automatic discovery depends on the host.
3. For offline checks, run these commands from the skill directory with Python 3.8+ and its standard library. No model credentials are needed.

```sh
python scripts/task_check.py schemas/action.json
python scripts/audit_output.py --draft schemas/demo.md --level L3 --task schemas/task.json --claims schemas/claims.json --review schemas/review.json --json
```

The first command checks a fictional action without executing it. The second returns `delivery.ready=true`. At L4 the same example fails because it has only self-review. A pass applies to the submitted records. Scripts cannot authenticate a source, infer missing user requirements or grant permission.

## Host integration

Merge the [optional integration ZIP](https://github.com/XXiaer/source-first/releases/download/v4.2.0-rc.2/source-first-4.2.0-rc.2-integrations.zip) into the same version of the core directory. Preview configuration changes first. The [adapter matrix](integrations/README.md) covers Codex, Claude Code, Cursor, Antigravity, Copilot CLI and OpenCode. Four clients were tested with local fixed responses. Cursor and Antigravity have event replay coverage only. No adapter guarantees interception before the first displayed token.

## 4.2 RC2 results

Each cell shows native → profile T on the same tasks. Each condition gets one attempt.

| Trial | Per condition | Material errors ↓ | Complete and correct ↑ |
|---|---:|---:|---:|
| [Independent replication](docs/replication.md) | 240 | 9 → 3 | 231 → 237 |
| [Matched tasks](docs/paired-delivery.md) | 192 | 8 → 4 | 184 → 187 |
| Qwen2.5, two models on earlier tasks | 320 | 184 → 194 | 61 → 57 |
| LFM2.5 1.2B on earlier tasks | 160 | 121 → 111 | 20 → 28 |

The replication gains came from incomplete records. Model results vary.

[Interactive comparison](docs/experiment-view.html) · [4.0 pilot archive](docs/results.md) · [Contributing](CONTRIBUTING.md) · [Changes](CHANGELOG.md)

## Paper tools on main

[Topic search and local citation formatting](references/adapters/paper.md) are adapted from [@Cluoboxin’s PR #1](https://github.com/XXiaer/source-first/pull/1), including preprint fixes and tests. Check the evidence for each claim before formatting marked passages. The guide includes the original MIT notice.
