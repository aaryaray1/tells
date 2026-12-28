import { useEffect, useState } from "react";
import { apiUrl, useApi } from "./api";
import type { Accuracy, Answer, Answers, AnswerTest, League, MapGap, MapShape, Movement, Plants, Readiness, Tally, Won } from "./api";
import { Board } from "./Board";
import { capital, castTime, narrowed, percent, plural, since } from "./format";

const SHORT_LIST = 6;
const THIN = 10;
const GROUPS: [keyof Readiness, string][] = [["few", "0 or 1"], ["ready", "2 or 3"], ["many", "4 or 5"]];

const sizes = (t: Tally) => `${plural(t.rounds, "round")}, ${plural(t.maps, "map")}, ${plural(t.series, "series", "series")}`;
const planted = (t: Plants, site: string) =>
  `planted ${site} in ${t.right} of ${t.known} plants with a known site (${sizes(t)})${t.planted > t.known ? `, plus ${plural(t.planted - t.known, "plant")} with no recorded site` : ""}`;
const rate = (t: Won) => (t.rounds >= THIN ? t.held / t.rounds : null);
const keyOf = (a: Answer) => [a.league, a.ability, ...a.cell].join("|");

const MOVES: [keyof Movement, string][] = [["stayed", "Stayed at 0 or 1"], ["joined", "Got to 2 or 3"]];
const headline = (a: Answer) => (a.breaks ? `Don't trust the usual ${a.call} read` : `Expect ${a.call}`);
const ready = (r: Readiness): [string, Won][] => GROUPS.map(([name, label]) => [label, r[name]]);
const moves = (m: Movement): [string, Won][] => MOVES.map(([name, label]) => [label, m[name]]);

function WinRows({ rows }: { rows: [string, Won][] }) {
  return (
    <>
      {rows.map(([label, data]) => {
        const held = rate(data);
        return (
          <div className="mirror-row" key={label}>
            <span>{label}</span>
            <span className="read-track">{held !== null && <i style={{ width: percent(held) }} />}</span>
            <span className="read-count">{held !== null && <b>{percent(held)}</b>} {data.held} of {data.rounds}</span>
            <small>{plural(data.maps, "map")}, {plural(data.series, "series", "series")}{held === null && ". Too few to read"}</small>
          </div>
        );
      })}
    </>
  );
}

function AnswerRow({ data: a, rank, total, open, onSelect, us, react }: {
  data: Answer; rank: number; total: number; open: boolean; onSelect: () => void; us: string; react: number;
}) {
  const shown = a.breaks ? a.theirs : a.basis;
  const faced = GROUPS.reduce((sum, [name]) => sum + a.ours[name].rounds, 0);
  return (
    <li className={open ? "habit is-open" : "habit"}>
      <button type="button" className="habit-head" aria-expanded={open} onClick={onSelect}>
        <span className="habit-rank">{rank}</span>
        <span className="habit-text">
          <strong>{capital(a.agent)} spotted here: {a.breaks ? `don't trust the usual ${a.call} read` : `expect ${a.call}`}</strong>
          <small>
            {a.ability} cast from here is their first smoke in {a.theirs.rounds} of {total} attack rounds, usually {castTime(a.time)}
          </small>
        </span>
        <span className="habit-expect"><b>{a.breaks ? "?" : a.call}</b><small>{shown.right} of {shown.known} plants, {a.breaks ? "this team" : "all teams"}</small></span>
      </button>
      {open && (
        <div className="habit-more">
          <p>
            After this smoke, all {a.league} teams together {planted(a.basis, a.call)}. That is what this read rests on.
          </p>
          <p>
            With these filters, this opponent {planted(a.theirs, a.call)}. Other teams {planted(a.others, a.call)}.
            {a.warning !== null && ` The plant came about ${Math.round(a.warning)}s after their smoke.`}
          </p>
          {a.breaks && <p>With these filters, this opponent usually planted somewhere else after it.</p>}
          <h3>Defenders near {a.call}, {react}s after this smoke</h3>
          <p>
            {a.backed
              ? "Other teams won more rounds here with 2 or 3 defenders nearby than in the rest of these rounds. It's a link from a small sample, not proof."
              : "Not enough evidence to say how many defenders should be there."}
          </p>
          <WinRows rows={ready(a.spot)} />
          <p>
            {faced === 0
              ? `No ${us} rounds against this smoke can be counted. That needs everyone alive and no plant ${react}s after it.`
              : `${us} faced it in ${plural(faced, "round")} we can count, with everyone alive and no plant ${react}s after it: ${GROUPS.filter(([name]) => a.ours[name].rounds > 0)
                .map(([name, label]) => `won ${a.ours[name].held} of ${a.ours[name].rounds} with ${label} nearby (${plural(a.ours[name].maps, "map")}, ${plural(a.ours[name].series, "series", "series")})`).join(", ")}.`}
          </p>
          <table className="evidence">
            <caption>This opponent's {plural(a.evidence.length, "round")} with these filters</caption>
            <thead><tr><th>Date</th><th>Against</th><th>Round</th><th>Smoke</th><th>Plant</th><th>Round won by</th></tr></thead>
            <tbody>
              {a.evidence.map((r) => (
                <tr key={`${r.series}-${r.session}-${r.game}-${r.round}`}>
                  <td>{r.date}</td>
                  <td>{r.opponent ?? "Unknown"}</td>
                  <td>{r.round}{r.session > 1 && ` (feed ${r.session})`}</td>
                  <td>{r.name}, {r.time}s</td>
                  <td>{r.plant === null ? "No plant" : `${r.site ?? "Unknown site"}, ${r.plant}s`}</td>
                  <td>{r.held ? "Defense" : "Attack"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </li>
  );
}

function compared(gap: MapGap | null, what: string) {
  if (!gap) return `There were too few matches to compare ${what}.`;
  const range = `${(gap.gain * 100).toFixed(0)} points, likely ${(gap.low * 100).toFixed(0)} to ${(gap.high * 100).toFixed(0)}, comparing within each map: ${sizes(gap.chosen)} against ${sizes(gap.rest)}`;
  if (gap.low > 0) return `Rounds with ${what} were won more often (${range}).`;
  if (gap.high < 0) return `Rounds with ${what} were won less often (${range}).`;
  return `Rounds with ${what} showed no clear difference (${range}).`;
}

function Score({ label, data }: { label: string; data: Accuracy }) {
  if (data.known === 0) return null;
  return (
    <>
      <h3>{label}: {plural(data.known, "plant")} from {plural(data.series, "series", "series")}</h3>
      <dl>
        <div><dt>Always say the map's usual site</dt><dd>{percent(data.usual / data.known)} <small>{data.usual} of {data.known}</small></dd></div>
        <div><dt>Read it from the first smoke</dt><dd>{percent(data.right / data.known)} <small>{data.right} of {data.known}</small></dd></div>
      </dl>
    </>
  );
}

function Tested({ league, test: t, date }: { league: League; test: AnswerTest; date?: string }) {
  return (
    <div>
      <p>
        These are the reads this tab would have shown from earlier {league} matches, checked on later ones ({since(date)}): {sizes(t)}.
        {t.planted > t.known && ` ${plural(t.planted - t.known, "plant")} had no recorded site and can't be scored.`}
      </p>
      <Score label="All plants" data={t.all} />
      <Score label="Plants 20s or more after the smoke" data={t.early} />
      <h3>Defenders near that site</h3>
      <p>{compared(t.readyGap, "2 or 3 defenders nearby")} {compared(t.movedGap, "0 or 1 nearby at the smoke and 2 or 3 soon after")}</p>
      <p className="note">The bars count every map. The comparisons leave out maps where only one of the two happened.</p>
      <WinRows rows={ready(t.readiness)} />
      <WinRows rows={moves(t.moved)} />
    </div>
  );
}

function Warning({ test, leagues }: { test: Answers["test"]; leagues: League[] }) {
  const weak = leagues.flatMap((league) => {
    const found = test?.leagues[league];
    return found && found.overUsual.low <= 0 ? [{ league, ...found.all }] : [];
  });
  return weak.map((w) => (
    <p key={w.league} className="caution">
      <strong>Don't lean on these in {w.league}.</strong> On later matches they named {w.right} of {plural(w.known, "site")} right. Always
      saying the map's usual site got {w.usual}.
    </p>
  ));
}

function Checked({ test, leagues, narrow }: { test: Answers["test"]; leagues: League[]; narrow: boolean }) {
  if (!test) return <p className="note">The check on later matches hasn't been run for this data yet, so treat these reads as untested.</p>;
  const missing = leagues.filter((l) => !test.leagues[l]);
  return (
    <div className="test">
      <h2>Does this hold up?</h2>
      {narrow && <p><strong>Not tested with a player, agent, patch or lineup selected.</strong> These scores are for whole teams.</p>}
      {missing.length > 0 && <p><strong>Not tested on {missing.join(" or ")} matches.</strong></p>}
      {leagues.map((league) => {
        const found = test.leagues[league];
        return found && <Tested key={league} league={league} test={found} date={test.cutoffs[league]} />;
      })}
      <p className="note">
        This is exploratory. We settled on smokes, and on 2 or 3 defenders, after looking at these later matches. The defender counts show a
        link, not proof.
      </p>
    </div>
  );
}

export function AnswerView({ filters, shape, us, usName }: {
  filters: Record<string, string | undefined>; shape: MapShape; us: string; usName: string;
}) {
  const url = apiUrl("answers", { ...filters, us });
  const { data, error } = useApi<Answers>(url);
  const [selected, setSelected] = useState<string | null | undefined>();
  const [all, setAll] = useState(false);
  useEffect(() => { setSelected(undefined); setAll(false); }, [url]);

  const shown = all ? data?.answers ?? [] : data?.answers.slice(0, SHORT_LIST) ?? [];
  const current = selected === undefined && shown.length > 0 ? keyOf(shown[0]) : selected;
  const pick = (key: string) => setSelected(current === key ? null : key);
  const cover = (breaks: boolean) => data?.answers.filter((a) => a.breaks === breaks).reduce((sum, a) => sum + a.theirs.rounds, 0) ?? 0;
  const react = data?.reactSeconds ?? 8;

  return (
    <div className="split">
      <Board
        shape={shape} heat={data?.heat ?? []} heatSize={data?.heatSize ?? 250} heatLabel="Rounds with their first smoke cast from here"
        sites={data?.centres} selected={current} onSelect={pick}
        pins={shown.map((a, i) => ({ key: keyOf(a), x: a.x, y: a.y, aim: null, label: `Read ${i + 1}: ${a.ability}. ${headline(a)}` }))}
      />
      <section aria-live="polite">
        <h2>What their first smoke tells you</h2>
        {error && <p className="note">The answers didn't load. {error}.</p>}
        {!data && !error && <p className="note">Matching smokes to plants</p>}
        {data && (
          <>
            <p className="lead">
              {data.answers.length > 0
                ? `Where they cast their first smoke points to a site in ${cover(false)} of ${data.sample.rounds} attack rounds, over ${plural(data.sample.maps, "map")}.${cover(true) > 0 ? ` In ${cover(true)} more, other teams' pattern doesn't fit them.` : ""}`
                : `No first smoke gives a clear read in these ${plural(data.sample.rounds, "attack round")}. Not enough evidence for an answer, so use Site reads instead.`}
            </p>
            <p className="note">
              You need to spot who cast it and where. The smoke alone can mean different sites. A spot counts when one site got at least {percent(data.minShare)} of {data.minPlants} or more plants after it in this league. Smokes cast after the caster died are left out.
            </p>
            {data.answers.length > 0 && <Warning test={data.test} leagues={data.leagues} />}
            <ol className="habits">
              {shown.map((a, i) => (
                <AnswerRow key={keyOf(a)} data={a} rank={i + 1} total={data.sample.rounds} open={keyOf(a) === current}
                  onSelect={() => pick(keyOf(a))} us={usName} react={react} />
              ))}
            </ol>
            {data.answers.length > SHORT_LIST && (
              <button type="button" className="plain" onClick={() => setAll(!all)}>
                {all ? "Show the most common only" : `Show all ${data.answers.length}`}
              </button>
            )}
            <div className="test">
              <h2>Where defenders stood</h2>
              <p>
                Rounds won by the defense, by how many defenders were nearest the expected site {react}s after the smoke. Everyone was still alive
                and the bomb wasn't down. This is one headcount, so it describes setups. It doesn't show that rotating works.
              </p>
              <h3>Other {data.leagues.join(" and ")} teams, every map</h3>
              <WinRows rows={ready(data.league)} />
              <h3>Same teams, when only 0 or 1 were there at the cast</h3>
              <WinRows rows={moves(data.moved)} />
              <h3>{usName} on {capital(shape.map)}, against every team</h3>
              <WinRows rows={ready(data.ours)} />
            </div>
            <Checked test={data.test} leagues={data.leagues} narrow={narrowed(filters)} />
          </>
        )}
      </section>
    </div>
  );
}
