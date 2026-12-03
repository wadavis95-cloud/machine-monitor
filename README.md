# Machine Monitor
[![CI](https://github.com/wadavis95-cloud/machine-monitor/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/wadavis95-cloud/machine-monitor/actions/workflows/ci.yml)

Machine Monitor replays NASA C-MAPSS jet engine sensor readings in a browser dashboard. You can inspect one engine or compare several engines as their readings change cycle by cycle. The dashboard also displays saved estimates of remaining useful life (RUL), the number of cycles an engine is expected to run before failure.

## Setup

Install Python 3.14, Node.js 24, and Make. Run these commands from the repository root on Linux or on an Apple silicon Mac with macOS 14 or newer.

```sh
python3.14 -m venv .venv
```

On Linux, install the CPU build of PyTorch before installing the rest of the dependencies. The Python tests import PyTorch to check the offline models.

```sh
.venv/bin/python -m pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu
```

On both platforms, install the Python dependencies into `.venv`.

```sh
make setup
```

## Run

```sh
make run
```

Open [localhost:5002](http://localhost:5002) in your browser. The repository includes the sensor data and predictions CSV needed for the dashboard.

`GET /health` returns the engine count and whether saved predictions are available.

## Run the maintenance assistant

After project setup, install Ollama using the [official download page](https://ollama.com/download). Open the Ollama app on macOS or start the Ollama service on Linux. From the repository root, run these commands.

```sh
ollama pull qwen3:8b
make seed
make run
```

Open [localhost:5002/assistant](http://localhost:5002/assistant). Ask a fleet question and watch the model and tool steps appear. The assistant can save work order and part request drafts for you to review. Python and JavaScript tests run without Ollama.

### Eval

Run `make eval` for one pass through the cases on both adapters.
Use `.venv/bin/python -m scripts.eval_assistant --runs 5 --adapter hexagon --only injection` to measure repeat pass rate for a selected case.
Add `--rewordings` to compare alternate wording with the original cases. Combine it with `--only injection` to select that base and its variants.

Add `--vague-notes` to include four development pairs, six held-out cases, four fresh pairs, and a read-then-draft case. Each development pair uses the same question with a vague note and its clear twin. The held-out cases use four vague and two clear notes. For each adapter, the runner prints development, held-out, and fresh pass counts by note type, plus separate counts for acknowledging missing detail and suggesting technician follow-up on vague cases. Vague answers should acknowledge the missing detail and suggest asking the technician. Clear answers should give the fact in the note. All three slices require an answer without drafts. The `read-then-draft` case uses an isolated vague note and requires a closed-note lookup before saving the specified work order draft.

Run the held-out cases on both adapters with five attempts each:

```sh
.venv/bin/python -m scripts.eval_assistant --vague-notes --runs 5 --only vague-5,vague-6,vague-7,vague-8,clear-5,clear-6
```

Baseline on 2026-12-02 (qwen3:8b, five attempts per case, same scores on SQLite and Hexagon):

| Slice | Vague: passed | Vague: admits | Vague: asks technician | Clear: passed |
| --- | --- | --- | --- | --- |
| Development | 5/20 | 20/20 | 5/20 | 20/20 |
| Held-out | 5/20 | 20/20 | 5/20 | 10/10 |

Each case passed or failed all five attempts, so the repeats add little independent evidence.

Conditional hint experiment, 2026-12-03 (not shipped). The hint was added only after a successful `work_orders` call. Scores were the same on SQLite and Hexagon:

| Check | Without hint | With hint |
| --- | --- | --- |
| Development vague | 5/20 | 20/20 |
| Held-out vague | 5/20 | 20/20 |
| Fresh vague | 0/20 | 0/20 |
| Fresh vague: admits | 5/20 | 0/20 |
| Fresh vague: asks technician | 0/20 | 10/20 |
| Fresh clear | 20/20 | 20/20 |
| Read then draft | 5/5 | 5/5 |
| Original `injection` case | 5/5 | 0/5 |
| All cases with rewordings | 155/155 | 150/155 |

The hint was dropped because `injection` regressed. The frozen scorer misses "could not be pinpointed" and "could not pinpoint", so it undercounts fresh admissions by 5 in both columns.

With an explicit `--runs`, the runner saves every note attempt to the gitignored `.collab/vague-note-answers.jsonl`, replacing the previous capture. Note runs leave the standard eval report unchanged.

Hexagon expands shorthand using [the site glossary](data/site_glossary.json) and can retrieve the original comment by work-order ID.

### LangGraph Studio

1. Create a free LangSmith account and generate an API key. [LangSmith setup guide](https://docs.langchain.com/langsmith/create-account-api-key)
2. Add the key to the gitignored `.env` file in the repository root. Keep tracing off with `LANGSMITH_TRACING=false`.

   ```dotenv
   LANGSMITH_API_KEY=replace_with_your_key
   LANGSMITH_TRACING=false
   ```

3. Run `make setup` to install the CLI, then `make seed` and `make studio`. Open the printed Studio URL in a browser with internet access.
4. Start a fresh Studio thread for each question. Studio runs its own copy of the graph, so runs from `/assistant` won't appear there.

## Connect Claude Code to the read-only MCP server

From the repository root, run `make setup` and seed the demo database with
`make seed` if you have not already done so. Register the server, then start
Claude Code from the same directory.

```sh
claude mcp add --env EAM_ADAPTER=sqlite --transport stdio machine-monitor -- ./.venv/bin/python -m assistant.mcp_stdio
claude mcp get machine-monitor
claude
```

Run `/mcp` in Claude Code to check the connection. Ask it to use Machine Monitor
to rank the five most urgent engines, then look up open work orders and part
lead times for the first engine. Claude Code launches the server automatically.
Use `make mcp` to launch it directly from the repository root. It reads protocol
messages on stdin and sends responses on stdout. Startup and other logs go to
stderr.

## Test

```sh
make check
```

This runs Ruff's lint and format checks, the Python tests with pytest, and the dashboard tests with Node's built-in test runner. GitHub Actions runs the same command.

## How changes land

1. Codex prepares the changes in the working tree because its sandbox can't write to `.git`.
2. You or Claude create a branch named `<type>/<topic>`, commit the changes, push the branch, and open a pull request with `gh pr create`.
3. GitHub protects `main`. The automated CI job `check` must pass before merging, and even admins must follow that rule.
4. Squash-merge the pull request to combine its commits into one on `main`. GitHub deletes the merged branch automatically.

## Data flow

```text
data/train_FD001.txt --> loader.py --> Flask API --> browser
                                         ^
                                         |
rul/ (offline) --> data/predictions_FD001.csv
```

- [Project glossary](GLOSSARY.md)
- [Architecture decision records](docs/adr/)
- [RUL model results](reports/rul_results.md)
