import { useEffect, useState } from "react";
import { apiUrl, useApi } from "./api";
import type { Answer, Answers, AnswerTest, MapShape, Readiness, Tally } from "./api";
import { Board } from "./Board";
import { capital, castTime, percent, plural } from "./format";

const SHORT_LIST = 6;
const THIN = 10;
const GROUPS: [keyof Readiness, string][] = [["few", "0 or 1"], ["ready", "2 or 3"], ["many", "4 or 5"]];

const sizes = (t: Tally) => `${plural(t.rounds, "round")}, ${plural(t.maps, "map")}, ${plural(t.series, "series", "series")}`;
const rate = (t: Tally & { held: number }) => (t.rounds >= THIN ? t.held / t.rounds : null);
const keyOf = (a: Answer) => [a.league, a.ability, ...a.cell].join("|");

function readyWins(r: Readiness) {
  const [few, ready, many] = GROUPS.map(([name]) => rate(r[name]));
  return few !== null && ready !== null && many !== null && ready > few && ready > many;
}

function ReadyRows({ data }: { data: Readiness }) {
  return (
    <>
      {GROUPS.map(([name, label]) => {
        const held = rate(data[name]);
        return (
          <div className="mirror-row" key={name}>
            <span>{label}</span>
            <span className="read-track">{held !== null && <i style={{ width: percent(held) }} />}</span>
            <span className="read-count">{held !== null && <b>{percent(held)}</b>} {data[name].held} of {data[name].rounds}</span>
            <small>{plural(data[name].maps, "map")}, {plural(data[name].series, "series", "series")}{held === null && ". Too few to read"}</small>
          </div>
        );
      })}
    </>
  );
}

function AnswerRow({ data: a, rank, total, open, onSelect, us, react }: {
  data: Answer; rank: number; total: number; open: boolean; onSelect: () => void; us: string; react: number;
}) {
  const planted = a.theirs.planted + a.others.planted;
  const right = a.theirs.right + a.others.right;
  const faced = GROUPS.reduce((sum, [name]) => sum + a.ours[name].rounds, 0);
  return (
    <li className={open ? "habit is-open" : "habit"}>
      <button type="button" className="habit-head" aria-expanded={open} onClick={onSelect}>
        <span className="habit-rank">{rank}</span>
        <span className="habit-text">
          <strong>{a.breaks ? `Don't trust the usual ${a.call} call` : `Expect ${a.call}, send help early`}</strong>
          <small>
            {a.ability} from here is their first smoke in {a.theirs.rounds} of {total} attack rounds, usually {castTime(a.time)}
          </small>
        </span>
        <span className="habit-expect"><b>{a.call}</b><small>{right} of {planted} plants</small></span>
      </button>
      {open && (
        <div className="habit-more">
          <p>
            This team planted {a.call} in {a.theirs.right} of {a.theirs.planted} plants after it ({sizes(a.theirs)}). Other teams did
            in {a.others.right} of {a.others.planted} ({sizes(a.others)}).
            {a.warning !== null && ` The plant came about ${Math.round(a.warning)}s after this team's smoke.`}
          </p>
          <p>
            {a.breaks
              ? "This team usually goes somewhere else after it, so hold your setup until you see more."
              : `Aim for 2 or 3 defenders at ${a.call} within ${react}s.`}{" "}
            {faced === 0
              ? `${us} has not faced this smoke with everyone alive.`
              : `${us} faced this smoke with everyone alive in ${plural(faced, "round")}, had 2 or 3 there in ${a.ours.ready.rounds}, and won ${a.ours.ready.held} of those.`}
          </p>
          <table className="evidence">
            <caption>All {plural(a.evidence.length, "round")} behind this read</caption>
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

function paying({ readyGap: gap }: AnswerTest) {
  if (!gap) return "There were too few rounds to compare how many defenders were there.";
  const range = `${(gap.gain * 100).toFixed(0)} points, likely ${(gap.low * 100).toFixed(0)} to ${(gap.high * 100).toFixed(0)}`;
  if (gap.low > 0) return `Having 2 or 3 defenders there went with more rounds won than all other numbers together (${range}, allowing for the map).`;
  if (gap.high < 0) return `Having 2 or 3 defenders there went with fewer rounds won (${range}, allowing for the map).`;
  return `The number of defenders there made no clear difference (${range}, allowing for the map).`;
}

function Checked({ test, leagues }: { test: Answers["test"]; leagues: string[] }) {
  if (!test) return <p className="note">The check on later matches hasn't been run for this data yet, so treat these calls as untested.</p>;
  const missing = leagues.filter((l) => !test.leagues[l]);
  return (
    <div className="test">
      <h2>Does this hold up?</h2>
      {missing.length > 0 && <p><strong>Not tested on {missing.join(" or ")} matches.</strong> All the later matches come from another league.</p>}
      {Object.entries(test.leagues).map(([league, t]) => (
        <div key={league}>
          <p>
            Calls made from earlier {league} matches, checked on {plural(t.planted, "later plant")} from {plural(t.plantedSeries, "series", "series")}:
          </p>
          <dl>
            <div><dt>Always say the map's usual site</dt><dd>{percent(t.usual / t.planted)} <small>{t.usual} of {t.planted}</small></dd></div>
            <div><dt>Call it from the first smoke</dt><dd>{percent(t.right / t.planted)} <small>{t.right} of {t.planted}</small></dd></div>
            {t.early.planted > 0 && (
              <>
                <div><dt>Usual site, when the smoke came 20s or more before the plant</dt><dd>{percent(t.early.usual / t.early.planted)} <small>{t.early.usual} of {t.early.planted}</small></dd></div>
                <div><dt>First smoke, in those same rounds</dt><dd>{percent(t.early.right / t.early.planted)} <small>{t.early.right} of {t.early.planted}</small></dd></div>
              </>
            )}
          </dl>
          <p>In {plural(GROUPS.reduce((n, [g]) => n + t.readiness[g].rounds, 0), "later round")} with everyone alive: {paying(t)}</p>
          <ReadyRows data={t.readiness} />
        </div>
      ))}
      <p className="note">This shows a link, not proof. Teams that read the attack well may also defend better for other reasons. It is also exploratory: we settled on smokes, and on 2 or 3 defenders, after looking at these later matches.</p>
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
  const covered = data?.answers.reduce((sum, a) => sum + a.theirs.rounds, 0) ?? 0;
  const react = data?.reactSeconds ?? 8;

  return (
    <div className="split">
      <Board
        shape={shape} heat={data?.heat ?? []} heatSize={data?.heatSize ?? 250} heatLabel="Rounds with their first smoke cast from here"
        sites={data?.centres} selected={current} onSelect={pick}
        pins={shown.map((a, i) => ({ key: keyOf(a), x: a.x, y: a.y, aim: null, label: `Answer ${i + 1}: ${a.ability}, expect ${a.call}` }))}
      />
      <section aria-live="polite">
        <h2>What to do when their first smoke goes up</h2>
        {error && <p className="note">The answers didn't load. {error}.</p>}
        {!data && !error && <p className="note">Matching smokes to plants</p>}
        {data && (
          <>
            <p className="lead">
              {data.answers.length > 0
                ? `Their first smoke gives a clear read in ${covered} of ${data.sample.rounds} attack rounds, over ${plural(data.sample.maps, "map")}. The other rounds had no clear read.`
                : `No first smoke gives a clear read in these ${plural(data.sample.rounds, "attack round")}. Not enough evidence for an answer, so use Site reads instead.`}
            </p>
            <p className="note">
              A smoke spot counts as a read when one site got at least {percent(data.minShare)} of {data.minPlants} or more plants after it in this league.
            </p>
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
              <h2>How many to send</h2>
              <p>
                Rounds won by the defense, by how many defenders were nearest the called site {react}s after the smoke. Everyone was still alive.
                {!readyWins(data.league) && " Here 2 or 3 does not clearly come out ahead, so treat the number as a guide only."}
              </p>
              <h3>Other {data.leagues.join(" and ")} teams, every map</h3>
              <ReadyRows data={data.league} />
              <h3>{usName} on {capital(shape.map)}, against every team</h3>
              <ReadyRows data={data.ours} />
            </div>
            <Checked test={data.test} leagues={data.leagues} />
          </>
        )}
      </section>
    </div>
  );
}
