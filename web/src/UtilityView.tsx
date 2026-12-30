import { useEffect, useState } from "react";
import { apiUrl, useApi } from "./api";
import type { EvidenceRow, Finding, HabitTest, League, MapShape, Utility } from "./api";
import { Board } from "./Board";
import { narrowed, capital, castTime, findingKey, percent, plural, sideName, since } from "./format";

const KIND_NAMES: Record<string, string> = {
  placeable: "Traps and placeables",
  recon: "Recon",
  smoke: "Smokes",
  stall: "Stall",
  flash: "Flashes",
};
const SHORT_LIST = 6;

type Filters = Record<string, string | undefined>;

export function HabitBar({ finding: f }: { finding: Finding }) {
  return (
    <div
      className="habit-bar"
      role="img"
      aria-label={`Seen in ${percent(f.rate)} of rounds, expect ${percent(f.expected)} next match, others do it in ${percent(f.others)}`}
    >
      <span className="bar-seen" style={{ width: percent(f.rate) }} />
      <span className="bar-expected" style={{ width: percent(f.expected) }} />
      <span className="bar-others" style={{ left: percent(f.others) }} />
    </div>
  );
}

function Evidence({ finding: f, filters }: { finding: Finding; filters: Filters }) {
  const url = apiUrl("evidence", {
    ...filters, side: f.side, player: f.player, agent: f.agent, league: f.league, ability: f.ability, cx: f.cell[0], cy: f.cell[1],
  });
  const { data, error } = useApi<EvidenceRow[]>(url);
  if (error) return <p className="note">The rounds didn't load. {error}. Pick the habit again to retry.</p>;
  if (!data) return <p className="note">Loading rounds</p>;
  return (
    <table className="evidence">
      <caption>
        {data.length < f.hits ? `Latest ${data.length} of ${f.hits} rounds` : `All ${plural(f.hits, "round")}`} behind this habit
      </caption>
      <thead>
        <tr><th>Date</th><th>Against</th><th>Round</th><th>Cast</th><th>Result</th></tr>
      </thead>
      <tbody>
        {data.map((r) => (
          <tr key={`${r.series}-${r.session}-${r.game}-${r.round}`}>
            <td>{r.date}</td>
            <td>{r.opponent ?? "Unknown"}</td>
            <td>{r.round}{r.session > 1 && ` (feed ${r.session})`}</td>
            <td>{r.time}s</td>
            <td>{r.won ? "Won" : "Lost"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function HabitRow(props: { finding: Finding; rank: number; open: boolean; onSelect: () => void; filters: Filters }) {
  const { finding: f, rank, open, onSelect, filters } = props;
  return (
    <li className={open ? "habit is-open" : "habit"} id={`habit-${rank}`}>
      <button type="button" className="habit-head" aria-expanded={open} onClick={onSelect}>
        <span className="habit-rank">{rank}</span>
        <span className="habit-text">
          <strong>{f.name}</strong> casts {f.abilityName} from here in {f.hits} of {f.rounds} {sideName(f.side)} rounds
          <small>{capital(f.agent)}, {plural(f.maps, "map")}, usually {castTime(f.time)}</small>
        </span>
        <span className="habit-expect">
          <b>{percent(f.expected)}</b>
          <small>expect next</small>
        </span>
        <HabitBar finding={f} />
      </button>
      {open && (
        <div className="habit-more">
          <p>
            Seen in {percent(f.rate)} of rounds. The true rate is likely {percent(f.low)} to {percent(f.high)}. Other {capital(f.agent)} players
            in the same league cast it from this area in {percent(f.others)} of rounds ({f.peers.hits} of {f.peers.rounds}, over {plural(f.peers.maps, "map")}).
          </p>
          <Evidence finding={f} filters={filters} />
        </div>
      )}
    </li>
  );
}

function outcome(t: HabitTest) {
  const range = `${percent(Math.abs(t.gain ?? 0))} ${(t.gain ?? 0) > 0 ? "lower" : "higher"}`;
  const blend = t.gain === null ? "repeating the player's past rate was exactly right, so the forecast couldn't beat it" : t.low > 0 || t.high < 0
    ? `the forecast's squared error was ${range} than repeating the player's past rate`
    : "the forecast wasn't clearly better than repeating the player's past rate";
  if (t.leagueLow > 0) return `${blend}, and its squared error was ${percent(t.leagueGain ?? 0)} lower than using other players' rate alone`;
  if (t.leagueHigh < 0) return `${blend}, but other players' rate alone was closer still, so treat these as history more than a forecast`;
  return `${blend}. It wasn't clearly better than other players' rate alone, so treat these as history more than a forecast`;
}

function Checked({ test, leagues, kind, filters }: { test: Utility["test"]; leagues: League[]; kind: string; filters: Filters }) {
  if (!test) return <p className="note">The check on later matches hasn't been run for this data yet, so treat these forecasts as untested.</p>;
  const scores = (Object.entries(test.kinds[kind] ?? {}) as [League, HabitTest][]).filter(([league]) => leagues.includes(league));
  const missing = leagues.filter((l) => !scores.some(([tested]) => tested === l));
  return (
    <p className="note">
      {missing.length > 0 && <strong>Not tested on {missing.join(" or ")} matches. </strong>}
      {narrowed(filters) && <strong>Not tested with a player, agent, patch or lineup selected. </strong>}
      {!filters.side && <strong>Not tested with both sides ranked together. </strong>}
      {scores.length > 0 && (narrowed(filters) || !filters.side) && "The check covers whole teams, one side at a time. "}
      {scores.map(([league, t]) => (
        <span key={league}>
          On later {league} matches ({since(test.cutoffs[league])}), {outcome(t)}. That covers {plural(t.habits, "habit")} by {plural(t.players, "player")},
          {" "}in {plural(t.rounds, "player round")} from {plural(t.series, "series", "series")}.{" "}
        </span>
      ))}
    </p>
  );
}

export function UtilityView({ filters, kinds, shape, kind, onKind }: {
  filters: Filters; kinds: string[]; shape: MapShape; kind: string; onKind: (kind: string) => void;
}) {
  const url = apiUrl("utility", { ...filters, kind });
  const { data, error } = useApi<Utility>(url);
  const [selected, setSelected] = useState<string | null>(null);
  const [all, setAll] = useState(false);
  useEffect(() => { setSelected(null); setAll(false); }, [url]);

  const tells = data?.findings.filter((f): f is Finding => f.edge !== null && f.edge > 0) ?? [];
  const shown = all ? tells : tells.slice(0, SHORT_LIST);
  const pick = (key: string) => setSelected((now) => (now === key ? null : key));

  return (
    <>
      <div className="switch" role="group" aria-label="Kind of utility">
        {kinds.filter((k) => KIND_NAMES[k]).map((k) => (
          <button key={k} type="button" aria-pressed={k === kind} onClick={() => onKind(k)}>{KIND_NAMES[k]}</button>
        ))}
      </div>
      <div className="split">
        <Board
          shape={shape} heat={data?.heat ?? []} heatSize={data?.heatSize ?? 250} heatLabel="Rounds with a cast from here"
          findings={shown} selected={selected} onSelect={pick}
        />
        <section aria-live="polite">
          <h2>What to expect</h2>
          <p className="key">
            <span><i className="key-expected" />Expect next match</span>
            <span><i className="key-seen" />Seen so far</span>
            <span><i className="key-others" />Others on this agent</span>
          </p>
          {error && <p className="note">The habits didn't load. {error}. Check that the Tells server is running.</p>}
          {!data && !error && <p className="note">Counting rounds</p>}
          {data && tells.length === 0 && (
            <p className="note">
              {data.sample.rounds === 0
                ? "No rounds match these filters. Remove one to widen the search."
                : data.findings.length > 0 && data.findings.every((f) => f.edge === null)
                  ? `These ${plural(data.sample.rounds, "round")} can't be compared with other teams.`
                  : `Nothing here stands out from other teams in ${plural(data.sample.rounds, "round")}. Try another kind of utility.`}
            </p>
          )}
          {data && data.uncompared > 0 && (
            <p className="note">
              {plural(data.uncompared, "player and agent pairing")} left out. Other teams in this league played fewer
              than {data.leastPeers} rounds on that agent and side here, too few to compare with.
            </p>
          )}
          {data && tells.length > 0 && <Checked test={data.test} leagues={data.leagues} kind={kind} filters={filters} />}
          <ol className="habits">
            {shown.map((f, i) => {
              const key = findingKey(f);
              return <HabitRow key={key} finding={f} rank={i + 1} open={key === selected} onSelect={() => pick(key)} filters={filters} />;
            })}
          </ol>
          {tells.length > SHORT_LIST && (
            <button type="button" className="plain" onClick={() => setAll(!all)}>
              {all ? "Show the strongest only" : `Show all ${tells.length}`}
            </button>
          )}
        </section>
      </div>
    </>
  );
}
