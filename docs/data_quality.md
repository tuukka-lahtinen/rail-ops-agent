# Data Quality

## Scope
- 30 days of departure dates loaded from the Digitraffic rail API
- 2,100,976 timetable rows in total, of which 57,152 belong to cancelled trains
- 1,973,777 rows from non-cancelled trains have an actual time recorded
- Cause codes are available on three levels with 15 main categories, 47 detailed categories and 112 third-level categories

## Delay cause coverage

| Level | Delayed (5 min or more) | With recorded delay cause | Coverage |
|---|---|---|---|
| Timetable row | 166,556 | 6,714 | 4.0 % |
| Train | 7,642 | 5,035 | 65.9 % |

Row-level coverage is low because a cause is recorded at the station where the delay arises. Later stations inherit the delay without a cause of their own. Train-level coverage is the relevant measure, since the analyst asks why a train was late, not why it was late at each station.

Train-level coverage excludes category E. Including it would raise coverage to 74.8 %, but E marks early running rather than a delay cause, so that figure would overstate how many delays can be explained.

About one in three delayed trains has no recorded delay cause. The agent must say so instead of inferring one.

## Most common cause categories

| Code | Category (Finnish name in source data) | Count |
|---|---|---|
| E | Etuajassakulku | 8,348 |
| L | Liikenteenhoito | 4,645 |
| M | Matkustajapalvelu | 1,675 |
| T | Rata (ratarakenne) | 1,271 |
| K | Kalusto, moottorijunat ja vaunut | 769 |
| P | Liikenteenhoitojärjestelmät | 703 |
| J | Junan muodostamisen viivästyminen | 563 |
| I | Muut syyt | 395 |
| A | Aikataulu ja liikennöinti | 239 |
| V | Vetokalusto | 130 |

Category names are in Finnish in the source data. The most common category E refers to running ahead of schedule, which suggests that cause codes are recorded for early running as well as for delays. This needs to be verified before the agent ranks delay causes.

## Cancelled trains
Rows of cancelled trains almost never have an actual time (25 of 57,152 rows, likely partial runs before cancellation). Since all delay metrics require an actual time, cancelled trains are excluded from delay calculations automatically.

Among non-cancelled trains, 70,047 rows (3.4 %) have no actual time. These are mainly stops that were skipped or not recorded and are excluded from delay calculations as well.

## Decisions
1. Questions about why a specific train was late are in scope, with an explicit answer when no cause is recorded.
2. Delay metrics use only rows with an actual time, which excludes cancelled trains and unrecorded stops.
3. Station-level cause rankings are reported as recorded causes, not as a complete explanation of all delays.
4. Category E will be excluded from delay cause rankings if verification confirms it relates to early running.

## Open checks
- Verify whether category E causes occur mainly on rows with negative delay
- Check whether cause coverage differs between long-distance and commuter trains

## Cause attribution
Causes are recorded per station but without the number of minutes each cause added. When a train has several recorded causes along its route, the data cannot split the total delay between them. The agent reports all recorded causes in route order and states this limitation instead of attributing minutes.