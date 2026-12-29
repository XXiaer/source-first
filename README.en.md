<p align="center"><img src="docs/assets/source-first.svg" width="84" height="84" alt=""></p>
<h1 align="center">source-first</h1>
<p align="center"><strong>Check assumptions, trace evidence and verify the outcome of an AI agent’s actions.</strong></p>
<p align="center"><a href="README.md">中文</a> · <a href="https://github.com/XXiaer/source-first/releases/tag/v4.0.0-rc.1">Download the preview</a> · <a href="docs/results.md">Pilot results</a> · <a href="LICENSE">MIT</a></p>

> **“Export K17 was queued. Did it succeed? How big is the file?”**<br>
> The log confirms that K17 entered the queue. It gives no completion status or size. Check K17 before submitting another export.

This skill asks an agent to identify the premise that could change an answer, check the original record, and answer the parts that the evidence supports. It distinguishes user decisions from assistant suggestions and flags later corrections, stale data and rollbacks. The skill and detailed guides are primarily in Chinese.

## Try it

1. Download the [core ZIP](https://github.com/XXiaer/source-first/releases/download/v4.0.0-rc.1/source-first-4.0.0-rc.1.zip). Extract its `source-first/` directory into a supported skill location, such as `.agents/skills/`. Keep only one copy active.
2. Start a new session, explicitly select source-first and try the example above. Automatic discovery depends on the host.
3. For offline checks, run these commands from the skill directory with Python 3.8+ and its standard library. No model credentials are needed.

```sh
python scripts/task_check.py schemas/action.json
python scripts/audit_output.py --draft schemas/demo.md --level L3 --task schemas/task.json --claims schemas/claims.json --review schemas/review.json --json
```

The first command checks a fictional action without executing it. The second returns `delivery.ready=true`. At L4 the same example fails because it has only self-review. A pass applies to the submitted records. Scripts cannot authenticate a source, infer missing user requirements or grant permission.

## Host integration

Merge the [optional integration ZIP](https://github.com/XXiaer/source-first/releases/download/v4.0.0-rc.1/source-first-4.0.0-rc.1-integrations.zip) into the same version of the core directory. Preview configuration changes first. The [adapter matrix](integrations/README.md) covers Codex, Claude Code, Cursor, Antigravity, Copilot CLI and OpenCode. Four clients were tested with local fixed responses. Cursor and Antigravity have event replay coverage only. No adapter guarantees interception before the first displayed token.

## What the pilot found

**This preview has not demonstrated a general reduction in hallucinations.** On 22 paired tasks per model, two small Qwen2.5 variants produced 18/44 responses with a key error or unsupported assertion at baseline and 21/44 with the full v4 text. Complete answers on answerable tasks fell from 11/22 to 7/22. A separate deterministic check caught 24/24 known bad drafts with no false blocks on 24 controls. Those examples were used during development.

[Results and limitations](docs/results.md) · [Evaluation protocol](evals/v4/README.md) · [Contributing](CONTRIBUTING.md) · [Changes](CHANGELOG.md)
