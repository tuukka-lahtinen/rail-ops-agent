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