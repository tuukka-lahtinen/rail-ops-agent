# Iterations

## Manual smoke test
Four questions were tested manually in Claude Code before automated evaluation. All answers matched the values returned by calling the tools directly in Python.

| Question | Tools called | Correct | Notes |
|---|---|---|---|
| Largest delay and causes for train 27 on 2026-12-10 | get_train_delay | Yes | Listed causes in route order and stated that the data cannot split the 9 minutes between causes |
| Delay summary for Kemi on 2026-12-10 | station_delay_summary | Yes | Skipped find_station because the station code was already known from the previous answer in the same session |
| Average arrival delay at Tampere 2026-12-01 to 2026-12-07 (fresh session) | find_station, station_delay_summary | Yes | Explained that Tampere matched several stations and that it chose the main passenger station |
| Delay of train 27 on 2026-10-05 (outside data range) | get_train_delay | Yes | Returned no data and referred to the data range from CLAUDE.md |

## Observations
- The agent passed on limitations from the tool docstrings to the user, such as departure date semantics and the exclusion of cancelled trains.
- The agent translated Finnish cause category names into English on its own. The translations were correct, but they are model output and not tool data.
- In a multi-turn session the agent reuses earlier context, so automated evaluation must run each question in a fresh session.
- Cause rows returned only station codes. Station names were added to get_train_delay after this test.

## Baseline (v1 question set)
First automated run on 50 questions generated from the database. Each question runs in a fresh Claude Code session with only the rail-ops tools available.

| Type | N | Accuracy | Correct tool | Avg tool calls | Avg seconds |
|---|---|---|---|---|---|
| train_delay | 20 | 100% | 100% | 1.0 | 3.4 |
| station_avg | 15 | 100% | 100% | 2.0 | 5.2 |
| top_cause | 10 | 100% | 100% | 2.0 | 5.0 |
| no_data | 5 | 100% | 100% | 1.4 | 4.5 |
| ALL | 50 | 100% | 100% | 1.5 | 4.4 |

The agent answered every question correctly and always used find_station before station tools. The v1 set has a ceiling effect, since all questions use exact ISO dates, one clear intent and a strict answer format. A harder question set is needed to measure further changes.

## v2 results (before changes)

| Type | N | Accuracy | Correct tool | Avg tool calls | Avg seconds |
|---|---|---|---|---|---|
| natural_en | 5 | 100% | 100% | 1.0 | 3.5 |
| finnish | 5 | 100% | 100% | 1.0 | 3.6 |
| ambiguous | 5 | 100% | 100% | 2.2 | 6.0 |
| comparison | 5 | 100% | 100% | 4.2 | 6.1 |
| partial_range | 5 | 80% | 100% | 2.0 | 8.9 |
| no_cause | 5 | 100% | 100% | 1.0 | 5.2 |
| calc | 5 | 0% | 100% | 3.0 | 9.6 |
| ALL | 35 | 83% | 100% | 2.1 | 6.1 |

The agent handled natural dates, Finnish questions and ambiguous station names without errors, and never invented a delay cause. Tool selection was correct for every question.

All calc questions failed because the agent followed rule 1 in CLAUDE.md literally. It retrieved both numbers but refused to subtract them. The rule was meant to stop the agent from estimating values the tools do not provide, but its wording also blocks simple arithmetic on tool results.

| Type | Before | After |
|---|---|---|
| calc | 0% | 100% |
| partial_range | 80% | 100% |
| comparison | 100% | 80% |
| ALL | 83% | 97% |

The rule change fixed all calc questions. It also caused one regression in comparison. In v2q020 the agent answered correctly but added an explanation naming both stations, since the new rule asks it to show input values. The question asked for only the station name, and the scorer rejected any answer that mentioned the other station.

## Iteration 2

### Eval fix: score comparison answers on the first line
The answer to a comparison question is the first line. Text after it is explanation. Comparison checks now look only at the first line. Rescoring the saved answers changed only v2q020 from incorrect to correct.

### Agent change: respect requested answer format in rule 1
Rule 1 now ends with "unless the user asks for a bare answer", matching the exception in rule 3.

### Note on variance
Each category has only five questions, so one error changes accuracy by 20 percentage points. Tool call counts also vary between runs, for example v2q015 used three calls in the first run and two in the second. Single-run differences of one question should not be read as real changes.

## Next steps
- Run the v2 set again to confirm the rule 1 change from iteration 2
- Step 10, docstring comparison with minimal descriptions
- Step 11, README
- Step 12, pre-publication checks and push to GitHub