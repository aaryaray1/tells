# Methodology

How Tells turns match files into forecasts, and how each forecast is checked. Measured results aren't in this file, because the data licence covers anything made from the matches. `python -m tells setup` works them out again on your machine, and every screen shows the ones that apply to it.

## From match files to rounds

Each feed is replayed one event at a time. A round starts when the barriers drop, so all times count from there. Rolled-back rounds and games are dropped. A few files hold two recordings of one match, and each is handled separately and used only if it is marked valid.

Every extraction also records rounds won per team and kills per player beside the official totals, so differences can be looked up. They don't stop the build. Rounds that can't be read are recorded with a reason.

When two position updates share one timestamp, the last one written is kept, so the same data always gives the same result.

## The checks

Every check follows the same rules.

1. **Split by time.** The first 70% of a league's rounds are the past and the rest are the future. VCT and Game Changers each get their own date, because their seasons end months apart. A series that crosses the date is left out. The data gives each map's start, so a series counts as over six hours after its last map began.
2. **Only the past is used.** Habits, comparison groups, thresholds and rankings for a check come from matches before the date.
3. **Test what the screen shows.** The check scores the same list, with the same limits, that a coach would have seen that day.
4. **Beat a simple guess.** Each forecast has a plain rival, listed below.
5. **Count matches, not rounds.** Rounds in one match resemble each other, so ranges come from redrawing whole series, or whole players for habits.

| Part | Forecast | Has to beat |
|---|---|---|
| Habits | How often a player will use an ability from one spot | The player's own past rate, and other players' rate |
| Site reads | Which site gets planted, from where most attackers stand at 10 seconds | Always naming the map's most common site |
| Answer it | Which site gets planted, from the first smoke | Always naming the map's usual site |
| Mirror | Whether a team that is worse than its peers stays worse | No link between earlier and later matches |

## Habits

The map is cut into 10 metre squares. A habit is one player, on one agent and side, casting one ability from one square. Two casts in one round count once.

A raw rate from 12 rounds is mostly luck. The forecast mixes the player's own rate with the rate of other players on the same agent, side, map and league, as if those others added a set number of rounds.

That number is chosen for each kind of ability and league. The past is split once more at its own 70% point, nine values from 4 to 400 are tried, and the one with the lowest error on the last part of the past is kept. The later test matches play no role in the choice. Without a choice, the number is 12.

Habits are ranked by how far the forecast is above the others' rate, so a spot everyone uses doesn't rank highly.

The range shown beside a habit is a 95% Wilson interval.

## Site reads

At 10 seconds, each living attacker is matched to the nearest site. The site with the most attackers is the team's lean, and ties go to the closer site. The forecast is what other teams planted after the same lean. Only plants at 15 seconds or later count, so the read always comes before the plant. The screen also shows a version that mixes in the team's own record, and a gradient boosting model that uses every position and cast.

## Answer it

For each round, Tells takes the attackers' first smoke and the square it was cast from. A square becomes a read when at least 10 plants followed it in that league and at least 70% went to one site. If this opponent mostly plants elsewhere after it, the read turns into a warning.

## Mirror

Each rate is compared with other teams in the same league, on the same maps and sides, and for lost utility on the same abilities. "Worse" means the whole 95% range is on the wrong side, with at least 30 chances over 3 series for the team and 100 chances over 5 series for the others.

## The Brief

A part is printed only if it passed in this league:

- **Habits:** the forecast's error is lower than the past rate's and lower than the others' rate, with both whole ranges above zero, on the habits this page would have printed. A habit that fails this can still be printed, marked "On record, not a forecast". Either way it must be expected in at least 20% of rounds, or it isn't worth planning around.
- **Site reads and first smokes:** more right calls than the simple guess, with the whole range above zero. Both are scored only on the calls this page would have printed, and the map must have scored calls of its own. A call is scored only on maps the app would already have offered before the date, and a site call only for a team that had already attacked there. A site is named only with 30 or more plants from other teams, at least half of them on that site and no tie. Otherwise the page says it's too close to call. If this team's own plants, 10 or more, went to another site more often, the line says so.
- **Fixes:** your team is worse than its peers, and teams that trailed their peers earlier still trailed them later. Across all teams, earlier results must also predict later ones, and both must still hold when any one team is left out of the data. Both whole ranges must be above zero.

Each pass must rest on at least 5 later series, habits also on 5 players, and fixes on 5 teams. With less, the part counts as untested. Results and samples are listed under "What passed, and what we left out". The Operator line is labelled as a record, because it isn't a tested forecast.

## Testing the checks themselves

`python -m tells.known_answers` plays six seasons of made-up matches with known patterns in them and runs the normal build and checks. It takes a few minutes. No match data is involved, so the result can be printed here: 44 of 78 real patterns were found, and 0 of 30 empty ones passed.

Most of the misses are habits, 25 of 34. The habit check doesn't ask whether a habit exists. It asks whether mixing in other players' rate clearly beats the player's own past rate, which is a harder question. So a habit marked "On record, not a forecast" may still be real. Six seasons is a small test, results move from season to season, and the patterns are simpler than real play.

## Known weak points

- The choice of smokes for Answer it, the headcount of 2 or 3 defenders, and the three Mirror measures were made after looking at later matches with a single cutoff date. They count as exploratory. The dates per league were chosen afterwards and applied once, with the same 70% rule.
- Choosing the mix for habits replaced a fixed 12 rounds after we had seen results on the later matches. The numbers are chosen on earlier matches only, but the idea came afterwards.
- A league or map with few matches gets wider ranges, or no check at all.
- Several parts are checked at once and the ranges aren't widened for that.
- Teams change players. A team's record can include people who have left, so the team list shows when each team last played.
