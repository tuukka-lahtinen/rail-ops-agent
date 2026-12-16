# Rail Ops Agent

An AI agent that answers operational questions about Finnish rail traffic from open data, built to learn the forward deployed engineering workflow end to end. The agent uses a small set of read-only tools exposed through the Model Context Protocol (MCP), and every answer is checked against ground truth computed directly from the database.

## Problem
A rail operations analyst reviews punctuality after the fact. The data is open and detailed, but answering simple questions still requires manual querying, joining several data sets and knowing the delay cause code system. Typical questions are how late a train was and why, how punctual a station was over a week, and which delay causes dominated in a period.

The agent should answer these questions accurately, show where each number comes from, and say clearly when the data cannot answer. The full problem definition is in [docs/problem.md](docs/problem.md).

## Architecture

```
Digitraffic rail API
        │  ingestion/load_days.py (write role)
        ▼
PostgreSQL (local)
        │  mcp_server/server.py (read-only role)
        ▼
MCP server with four tools
        │  stdio
        ▼
Claude Code as the agent (CLAUDE.md rules)
        │  claude -p, one fresh session per question
        ▼
evals/run_evals.py (scores answers against database ground truth)
```

| Tool | Purpose |
|---|---|
| `find_station` | Look up station codes by name |
| `get_train_delay` | Largest arrival delay of one train and its recorded causes in route order |
| `station_delay_summary` | Average arrival delay and share of late arrivals at one station over a date range |
| `top_delay_causes` | Most common delay cause categories over a date range |

All calculations run in SQL, not in the model. The agent never writes its own SQL.

## Data
Source is the [Digitraffic rail traffic API](https://www.digitraffic.fi/en/railway-traffic/) by Fintraffic, 30 days of departure dates from 2026-11-15 to 2026-12-14, about 2.1 million timetable rows. The data contains no personal information.

Findings from the data quality check that shaped the design ([docs/data_quality.md](docs/data_quality.md))

- **Delay causes are recorded for 65.9 % of delayed trains.** About one in three delayed trains has no cause, so the agent must say so instead of inferring one.
- **Cause category E means early running, not a delay cause.** All 8,348 rows with code E had a negative delay. Without this check, the agent would have reported running ahead of schedule as the most common reason for delays. Category E is excluded from all cause outputs.
- **Causes have no minutes attached.** When a train has several causes along its route, the data cannot split the delay between them.

## Evaluation
Questions are generated from the database with ground truth computed by the same SQL logic as the tools. Each question runs in a fresh Claude Code session in which only the rail-ops tools are available.

**v1 set, 50 questions** covering train delays, station averages, top causes and questions without data. The agent reached 100 % on the first run, which showed a ceiling effect.

**v2 set, 35 harder questions** in seven categories.

| Category | Tests | First run | Final |
|---|---|---|---|
| natural_en | Dates without year or ISO format | 100% | 100% |
| finnish | Question and date in Finnish | 100% | 100% |
| ambiguous | Station name matching several stations | 100% | 100% |
| comparison | Two stations, one clear winner | 100% | 100% |
| partial_range | Date range running past the data | 80% | 100% |
| no_cause | Delayed train without any recorded cause | 100% | 100% |
| calc | Difference between a train delay and a station average | 0% | 100% |
| **All** | | **83%** | **100%** |

Tool selection was correct for every question in every run. The full log with all runs is in [docs/iterations.md](docs/iterations.md).

## Key findings

**A rule written too strictly blocked useful answers.** The first rule told the agent never to calculate. It applied this to simple subtraction of two tool results and refused every calc question, although it had both numbers. The fix allows simple arithmetic on tool results when the user asks, as long as the inputs and the calculation are shown.

**Fixing one category caused a regression in another.** After the rule change, the agent started adding explanations to comparison answers that asked for only a station name. Running the full set after every change caught this, and a second rule change restored the requested answer format.

**Two errors were in the scorer, not the agent.** One answer used a typographic minus sign (U+2212) that the number parser did not recognise, and one comparison answer was rejected because its explanation named both stations. Every error was checked by hand before changing the agent.

**Docstrings mattered less than expected.** Replacing all tool descriptions with two words barely changed accuracy. The traces disproved the first explanation, that the agent guessed station codes. Instead it called the station tool twice, first with the requested range and then with the range cut to the last date in the data, to check how the tool handles dates outside the data. Parameter names, error messages and the agent rules carried much of the guidance usually attributed to docstrings. A tool that returns the date range its data actually covers would remove the need for that second call.

**Limitations of the results.** Each v2 category has five questions, so one error changes accuracy by 20 percentage points, and agent behaviour varies between runs. The results come from one model and 30 days of data.

## Security design
- **Read-only database role** for the MCP server. A bug or a prompt injection cannot change data.
- **No free-form SQL.** The agent can only call four tools that run parameterised queries with validated inputs.
- **Restricted evaluation runs.** Built-in tools such as the shell and file access are disabled, claude.ai connectors are turned off, and any tool outside the rail-ops server is denied automatically.
- **Secrets stay local.** Database passwords live in `.env`, which is git-ignored and blocked from the agent by a deny rule in `.claude/settings.json`. Commits are scanned with gitleaks before they are created.

## Reusability
The architecture is domain-agnostic. Only the data connector, the tool layer and the eval set are specific to rail traffic. The same MCP server pattern, evaluation framework and model-agnostic agent interface can be deployed to other industries such as energy markets or maritime operations, depending on the customer's data and needs. The evaluation runner calls the agent through a single function, so another model or MCP client can be evaluated without changing the scoring code.

## How to run

Requirements are Python 3.10 or later, PostgreSQL, and Claude Code signed in with a Claude subscription. No paid API calls are needed.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create the database, tables and roles.

```bash
createdb railops
psql -d railops -f db/schema.sql
psql -d railops
```

```sql
CREATE ROLE rail_writer LOGIN;
CREATE ROLE rail_reader LOGIN;
\password rail_writer
\password rail_reader
GRANT CONNECT ON DATABASE railops TO rail_writer, rail_reader;
GRANT USAGE ON SCHEMA public TO rail_writer, rail_reader;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO rail_writer;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO rail_reader;
\q
```

To scan commits for secrets, install gitleaks and the pre-commit hook.

```bash
brew install gitleaks
pre-commit install
```

Copy `.env.example` to `.env` and add the passwords. Then load data, register the MCP server and run the evaluations.

```bash
python ingestion/load_days.py 30
claude mcp add rail-ops -- "$(pwd)/.venv/bin/python" "$(pwd)/mcp_server/server.py"
python evals/make_questions.py
python evals/make_questions_v2.py
python evals/run_evals.py --questions evals/questions.jsonl
python evals/run_evals.py --questions evals/questions_v2.jsonl
```

Question sets are generated from the loaded data, so results on a different date range will differ from the tables above.

## Repository structure

```
db/schema.sql              Database schema
ingestion/load_days.py     Digitraffic ingestion
mcp_server/server.py       MCP server with four read-only tools
mcp_server/server_minimal.py  Same server with two-word docstrings, used in the ablation test
evals/                     Question generators, question sets and evaluation runner
docs/                      Problem definition, data quality findings and iteration log
CLAUDE.md                  Agent rules
```

## Data source
Source: Fintraffic / digitraffic.fi, license CC 4.0 BY
