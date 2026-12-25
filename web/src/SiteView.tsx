import { useState } from "react";
import { apiUrl, useApi } from "./api";
import type { Lean, MapShape, SiteReads } from "./api";
import { Board } from "./Board";
import { capital, percent, plural } from "./format";

const THIN = 10;

function LeanRow({ lean }: { lean: Lean }) {
  return (
    <li>
      <h3>Most attackers nearest {lean.lean}</h3>
      {lean.sites.map((s) => (
        <div key={s.site} className="read-row">
          <b>{s.site}</b>
          <span className="read-track">
            <i style={{ width: percent(s.others) }} />
            {lean.rounds > 0 && <span className="bar-others" style={{ left: percent(s.hits / lean.rounds) }} />}
          </span>
          <span>{percent(s.others)}</span>
          <span className="read-count">{lean.rounds > 0 ? `${s.hits} of ${lean.rounds}` : "No rounds"}</span>
        </div>
      ))}
      <p className="note">
        Forecast from {plural(lean.othersRounds, "round")} by other teams.
        {lean.rounds < THIN && " Too few rounds by this team to read its own record."}
      </p>
    </li>
  );
}

function TestResult({ test, map, at }: { test: NonNullable<SiteReads["test"]>; map: string; at: number }) {
  const here = test.maps[map];
  const shown = here ?? test.overall;
  return (
    <div className="test">
      <h2>Does this hold up?</h2>
      <p>
        Checked on {plural(shown.rounds, "later planted round")} {here ? `on ${capital(map)}` : "across all maps"}, from{" "}
        {plural(shown.series, "series", "series")} the forecast never saw. How often each method named the right site:
      </p>
      <dl>
        <dt>Always say the map's most common site</dt><dd>{percent(shown.league)}</dd>
        <dt>Always say the team's favourite site</dt><dd>{percent(shown.team)}</dd>
        <dt>This forecast, from the {at}s lean</dt><dd>{percent(shown.general)}</dd>
        <dt>Same, mixed with the team's own record</dt><dd>{percent(shown.table)}</dd>
        <dt>Model using every position and cast</dt><dd>{percent(shown.model)}</dd>
      </dl>
      <p className="note">
        Across all maps, a team's own record made the forecast slightly worse ({percent(test.overall.table)} against{" "}
        {percent(test.overall.general)} over {plural(test.overall.rounds, "round")}). Read where they stand, not where they went last time.
      </p>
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
          heatLabel={`Rounds with an attacker here at ${data?.at ?? 10}s before a plant on ${site}`}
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
              {plural(data.sample.maps, "map")}. Everything below is about those rounds only.
            </p>
            <p className="key">
              <span><i className="key-expected" />Forecast for any team</span>
              <span><i className="key-others" />This team so far</span>
            </p>
            <ol className="reads">{data.leans.map((lean) => <LeanRow key={lean.lean} lean={lean} />)}</ol>
            {data.test && <TestResult test={data.test} map={shape.map} at={data.at} />}
          </>
        )}
      </section>
    </div>
  );
}
