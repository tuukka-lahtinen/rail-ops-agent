# Iterations

## Manual smoke test
Four questions were tested manually in Claude Code before automated evaluation. All answers matched the values returned by calling the tools directly in Python.

| Question | Tools called | Correct | Notes |
|---|---|---|---|
| Largest delay and causes for train 27 on 2026-12-10 | get_train_delay | Yes | Listed causes in route order and stated that the data cannot split the 9 minutes between causes |
| Delay summary for Kemi on 2026-12-10 | station_delay_summary | Yes | Skipped find_station because the station code was already known from the previous answer in the same session |
| Average arrival delay at Tampere 2026-12-01 to 2026-12-07 (fresh session) | find_station, station_delay_summary | Yes | Explained that Tampere matched several stations and that it chose the main passenger station |
| Delay of train 27 on 2026-10-05 (outside data range) | get_train_delay | Yes | Returned no data and referred to the data range from CLAUDE.md |

### Observations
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

## v2 question set, first run
The v2 set has 35 questions in seven categories, covering natural dates, Finnish questions, ambiguous station names, comparisons, date ranges that run past the data, delays without a recorded cause and simple arithmetic on tool results.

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

All calc questions failed because the agent followed rule 1 in CLAUDE.md literally. It retrieved both numbers but refused to subtract them. The rule was meant to stop the agent from estimating values the tools do not provide, but its wording also blocks simple arithmetic on tool results. In its refusal the agent also noted that train delays are whole minutes, so a one-decimal difference overstates precision.

## Iteration 1

### Eval fix, Unicode minus sign
v2q024 was scored wrong although the answer was correct. The agent wrote the result with a typographic minus sign (U+2212), which the number parser did not recognise. The parser now normalises it to an ASCII hyphen. Rescoring the saved answers changed only v2q024 from incorrect to correct.

### Agent change, rule 1 in CLAUDE.md
Before the change, rule 1 said "Never calculate or estimate them yourself". Rule 1 now forbids estimated or invented values but allows simple arithmetic on tool results when the user asks for it, as long as the inputs and the calculation are shown.

### Result

| Type | Before | After |
|---|---|---|
| calc | 0% | 100% |
| partial_range | 80% | 100% |
| comparison | 100% | 80% |
| ALL | 83% | 97% |

The rule change fixed all calc questions. It also caused one regression in comparison. In v2q020 the agent answered correctly but added an explanation naming both stations, since the new rule asks it to show input values. The question asked for only the station name, and the scorer rejected any answer that mentioned the other station.

## Iteration 2

### Eval fix, score comparison answers on the first line
The answer to a comparison question is the first line. Text after it is explanation. Comparison checks now look only at the first line. Rescoring the saved answers changed only v2q020 from incorrect to correct.

### Agent change, respect requested answer format in rule 1
Rule 1 now ends with "unless the user asks for a bare answer", matching the exception in rule 3.

### Result

| Type | Iteration 1 | Iteration 2 |
|---|---|---|
| comparison | 80% | 100% |
| ALL | 97% | 100% |

The rule change removed the extra explanation from comparison answers, so v2q020 now returns only the station name. All other categories stayed at 100%. The v2 set now also has a ceiling effect.

### Note on variance
Each category has only five questions, so one error changes accuracy by 20 percentage points. Tool call counts also vary between runs, for example v2q015 used three calls in one run and two in another. Single-run differences of one question should not be read as real changes.

## Docstring comparison
All four tool docstrings were replaced with two-word descriptions such as "Train delay." and both question sets were run again. Function code, parameter names, error messages and CLAUDE.md stayed the same, so they still gave the agent hints. The result measures the effect of docstrings alone.

| Set | Measure | Full docstrings | Minimal docstrings |
|---|---|---|---|
| v1 | ALL accuracy | 100% | 100% |
| v1 | Avg tool calls | 1.5 | 1.5 |
| v2 | ALL accuracy | 100% | 97% |
| v2 | Avg tool calls | 2.0 | 2.2 |
| v2 | partial_range avg tool calls | 2.0 | 3.0 |
| v2 | partial_range avg seconds | 8.9 | 10.0 |

Minimal docstrings had almost no effect on accuracy. The one error (v2q024) was a correct answer phrased as "2.0 minutes early", which the scorer cannot match to -2.0, so it is more likely run-to-run variance than an effect of the docstrings.

The effect showed in efficiency instead. In partial_range questions the agent needed one extra tool call on average. The first hypothesis was that the agent guessed station codes and corrected itself after an error message. The traces disproved this, since every question started correctly with find_station. Instead the agent called station_delay_summary twice for the same station, first with the requested range and then with the range cut to the last date in the data. The pattern was identical in all five questions, for example 2026-12-11 to 2026-12-20 followed by 2026-12-11 to 2026-12-14. Without the full docstring the agent did not know how the tool handles dates outside the data, so it checked by querying again.

Docstrings mattered less than expected because the agent received the same guidance from other sources. Parameter names and types describe the inputs, error messages tell the agent how to recover, CLAUDE.md rule 4 tells it to look up station names and rule 5 states the data range. With only four well-named tools there is little room for a wrong choice. With a larger tool set, docstrings would likely matter more.

A design improvement follows from this. The tool returns the requested date range but not the range the data actually covers. Returning a field such as data_available_to would let the agent see the limitation directly in the result, independent of how the docstring is worded.

## Next steps
- Step 11, README
- Step 12, pre-publication checks and push to GitHub
- Optional iteration 3, return data_available_to from station tools
