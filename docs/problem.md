# Problem Definition

## Context
Finnish rail traffic generates detailed open data on every train, station stop and recorded delay cause. Answering simple operational questions from this data still requires manual querying, joining several data sets and knowing the cause code system. This project tests whether an AI agent with a small set of controlled tools can answer these questions accurately and admit when it cannot.

## User
A rail traffic operations analyst who reviews punctuality after the fact. The analyst knows the rail network well but does not write SQL and needs fast, verifiable answers for daily and weekly reporting.

## Decisions supported
- Which trains and stations need follow-up after a disruption
- Which delay causes dominate at a given station or period
- Whether punctuality at a station is improving or getting worse

## In-scope questions
1. How many minutes was train 27 delayed on 3 December 2026, and at which station was the delay largest?
2. What was the average arrival delay at Tampere between 1 and 7 December 2026?
3. What share of trains arriving at Helsinki were more than 5 minutes late on a given day?
4. What were the three most common delay cause categories at Oulu last week?
5. Which recorded causes explain the delay of train 9 on a given date?
6. Which station had the highest share of delayed arrivals in a given week?

## Out of scope
- Forecasting future delays
- Explaining causes that are not recorded in the data
- Real-time passenger information
- Any data about individual employees or passengers

## Data
- Source is the Digitraffic rail traffic API by Fintraffic (digitraffic.fi)
- License is CC BY 4.0, attribution required
- No personal data is collected or stored
- Coverage starts with 30 days of historical train data

## Success metrics
| Metric | Target |
|---|---|
| Numeric answers correct within 1 minute | 90 % or higher |
| Correct delay cause category, where a cause is recorded | 85 % or higher |
| Correct refusal when data is missing | 100 % |
| Correct tool selected on first call | 90 % or higher |

## Constraints
- The agent can only use predefined read-only tools and never writes its own SQL
- Every number in an answer must come from a tool result
- No paid API calls, evaluation runs on a Claude subscription through Claude Code
- The tool layer must stay model-agnostic through MCP

## Risks and assumptions
- Delay causes may be missing for a share of delayed trains, which limits cause questions (to be measured in data_quality.md)
- Station names may be ambiguous, so the agent needs a station lookup tool
- Evaluation results depend on the current model version and may change over time