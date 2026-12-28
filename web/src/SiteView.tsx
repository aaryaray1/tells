import { useState } from "react";
import { apiUrl, useApi } from "./api";
import type { Lean, League, MapShape, Method, SiteReads, SiteTest } from "./api";
import { Board } from "./Board";
import { narrowed, capital, percent, plural, since } from "./format";

const THIN = 10;
const METHODS: [Method, string][] = [
  ["league", "Always say the map's most common site"],
  ["team", "Always say the team's favourite site"],
  ["general", "This forecast, from where most attackers stand"],
  ["table", "Same, mixed with the team's own record"],
  ["model", "Model using every position and cast"],
];

function LeanRow({ lean }: { lean: Lean }) {
  return (
    <li>
      <h3>Most attackers nearest {lean.lean}</h3>
      <div className="read-row read-names" aria-hidden="true">
        <span /><span /><span>Other teams</span><span>This team</span>
      </div>
      {lean.sites.map((s) => (
        <div key={s.site} className="read-row">
          <b>{s.site}</b>
          <span className="read-track">
            {s.others !== null && <i style={{ width: percent(s.others) }} />}
            {lean.rounds > 0 && <span className="bar-others" style={{ left: percent(s.hits / lean.rounds) }} />}
          </span>
          <span className="read-count">
            {s.others === null ? "No rounds" : <><b>{percent(s.others)}</b> {s.othersHits} of {lean.othersRounds}</>}
          </span>
          <span className="read-count">{lean.rounds > 0 ? `${s.hits} of ${lean.rounds}` : "No rounds"}</span>
        </div>
      ))}
      <p className="note">
        {lean.othersRounds === 0
          ? "No other team has started this way here, so there is no forecast."
          : `Forecast from ${plural(lean.othersRounds, "round")} by other teams over ${plural(lean.othersMaps, "map")}.`}
        {lean.rounds > 0 && ` This team's record covers ${plural(lean.rounds, "round")} over ${plural(lean.maps, "map")}.`}
        {lean.rounds > 0 && lean.rounds < THIN && " That is too few to read."}
      </p>
    </li>
  );
}

function verdict({ overall, tableOverGeneral: gap }: SiteTest) {
  const counts = `${overall.correct.table} right against ${overall.correct.general}, of ${plural(overall.rounds, "round")}`;
  if (gap.high < 0) return `Adding a team's own record made the forecast worse (${counts}). Read where they stand, not where they went last time.`;
  if (gap.low > 0) return `Adding a team's own record made the forecast better (${counts}).`;
  return `Adding a team's own record made no clear difference (${counts}).`;
}

function TestResult({ test, league, date, map }: { test: SiteTest; league: League; date?: string; map: string }) {
  const here = test.maps[map];
  const shown = here ?? test.overall;
  const tested = plural(Object.keys(test.maps).length, "map");
  return (
    <>
      {!here && <p><strong>Not tested on {capital(map)} in {league}.</strong> It has too few planted rounds on one side of the test date.</p>}
      <p>
        {here ? `On ${capital(map)}, checked` : `On the ${tested} we could test, checked`} on {plural(shown.rounds, "later planted round")} from{" "}
        {plural(shown.series, "series", "series")} the forecast never saw. They are {league} matches {since(date)}. How often each method named the right site:
      </p>
      <dl>
        {METHODS.map(([key, name]) => (
          <div key={key}><dt>{name}</dt><dd>{percent(shown[key])} <small>{shown.correct[key]} of {shown.rounds}</small></dd></div>
        ))}
      </dl>
      <p className="note">Across the {tested} tested: {verdict(test)}</p>
    </>
  );
}

function Checked({ test, leagues, map, narrow }: { test: SiteReads["test"]; leagues: League[]; map: string; narrow: boolean }) {
  if (!test) return <p className="note">The check on later matches hasn't been run for this data yet, so treat these forecasts as untested.</p>;
  const missing = leagues.filter((l) => !test.leagues[l]);
  return (
    <div className="test">
      <h2>Does this hold up?</h2>
      {narrow && <p><strong>Not tested with a player, agent, patch or lineup selected.</strong> These scores are for whole teams.</p>}
      {missing.length > 0 && <p><strong>Not tested on {missing.join(" or ")} matches.</strong></p>}
      {leagues.map((league) => {
        const found = test.leagues[league];
        return found && <TestResult key={league} test={found} league={league} date={test.cutoffs[league]} map={map} />;
      })}
    </div>
  );
}

export function SiteView({ filters, shape }: { filters: Record<string, string | undefined>; shape: MapShape }) {
  const { data, error } = useApi<SiteReads>(apiUrl("sites", filters));
  const [chosen, setChosen] = useState("A");
  const site = data && !data.sites.includes(chosen) ? data.sites[0] : chosen;

  return (
    <div className="split">
      <div>
        <Board
          shape={shape} heat={data?.heat[site] ?? []} heatSize={data?.heatSize ?? 250} sites={data?.centres}
          heatLabel={`Rounds with a living attacker here at ${data?.at ?? 10}s before a plant on ${site}`}
        />
        <div className="switch is-small" role="group" aria-label="Site planted">
          {data?.mix.map((m) => (
            <button key={m.site} type="button" aria-pressed={m.site === site} onClick={() => setChosen(m.site)}>
              Planted {m.site} ({m.rounds})
            </button>
          ))}
        </div>
      </div>
      <section aria-live="polite">
        <h2>Where the attack goes from {data?.at ?? 10} seconds</h2>
        {error && <p className="note">The site reads didn't load. {error}.</p>}
        {!data && !error && <p className="note">Following the attackers</p>}
        {data && (
          <>
            <p className="lead">
              They planted at {data.at + 5}s or later in {data.planted} of {plural(data.sample.rounds, "attack round")}, over{" "}
              {plural(data.sample.maps, "map")}. The data shows both the site and the early positions in {data.readable} of those plants,
              and everything below uses only them.
            </p>
            <p className="key">
              <span><i className="key-expected" />Forecast from other teams</span>
              <span><i className="key-others" />This team so far</span>
            </p>
            <ol className="reads">{data.leans.map((lean) => <LeanRow key={lean.lean} lean={lean} />)}</ol>
            <Checked test={data.test} leagues={data.leagues} map={shape.map} narrow={narrowed(filters)} />
          </>
        )}
      </section>
    </div>
  );
}
