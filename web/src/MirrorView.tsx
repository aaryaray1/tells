import { useState } from "react";
import { apiUrl, useApi } from "./api";
import type { Brief, Comparison, Counts, League, MapShape, Mirror, MirrorMetric, MirrorTest } from "./api";
import { Board } from "./Board";
import { capital, leagueNote, narrowed, percent, plural } from "./format";

const NAMES: Record<MirrorMetric["metric"], { title: string; heat: string }> = {
  untraded: { title: "Deaths nobody trades", heat: "Rounds with an untraded death here" },
  early: { title: "Early deaths", heat: "Rounds with an early death here" },
  unused: { title: "Utility lost at death", heat: "Rounds with utility lost here" },
};
const VERDICTS: Record<Comparison["verdict"], string> = {
  worse: "Worse than other teams",
  better: "Better than other teams",
  level: "No clear difference",
  thin: "Too few rounds to judge",
};
const ORDER: Comparison["verdict"][] = ["worse", "level", "thin", "better"];

const points = (gap: number) => `${Math.abs(gap * 100).toFixed(1)} points`;

const versus = (gap: number) =>
  Math.abs(gap) < 0.0005 ? "level with others" : `${points(gap)} ${gap > 0 ? "worse" : "better"} than others`;
const sizes = (c: Counts, unit: string) =>
  `${plural(c.chances, unit, unit === "ability" ? "abilities" : `${unit}s`)}, ${plural(c.rounds, "round")}, ${plural(c.maps, "map")}, ${plural(c.series, "series", "series")}`;

function Row({ label, data, unit }: { label: string; data: Comparison; unit: string }) {
  if (data.rate === null) return <p className="note">{label}: no rounds.</p>;
  const { matched } = data;
  const partial = matched.chances < data.chances;
  const shown = matched.rate === null ? data : matched;
  return (
    <div className="mirror-row">
      <span>{label}</span>
      <span className="read-track">
        <i style={{ width: percent(shown.rate ?? 0) }} />
        {data.peers !== null && <span className="bar-others" style={{ left: percent(data.peers) }} />}
      </span>
      <span className="read-count"><b>{percent(shown.rate ?? 0)}</b> {shown.hits} of {shown.chances}</span>
      <small>
        {VERDICTS[data.verdict]}. This team: {sizes(shown, unit)}.{" "}
        {data.peers === null
          ? "Other teams in this league played too little here to compare."
          : `Others ${percent(data.peers)}, matched to this team's mix, from ${sizes(data.others, unit)}.`}
        {partial && matched.rate !== null && ` ${data.chances - matched.chances} more had too few others to compare. With them, this team is at ${percent(data.rate)} (${data.hits} of ${data.chances}).`}
      </small>
    </div>
  );
}

function Breakdown({ caption, head, rows, unit }: {
  caption: string; head: string; rows: (Brief & { key: string; name: string })[]; unit: string;
}) {
  return (
    <table className="evidence">
      <caption>{caption}</caption>
      <thead><tr><th>{head}</th><th>Compared</th><th>Others</th><th>All</th></tr></thead>
      <tbody>
        {rows.flatMap((r) => [
          <tr key={r.key}>
            <td>{r.name}</td>
            <td>{r.matched.rate === null ? "None" : `${percent(r.matched.rate)}, ${r.matched.hits} of ${r.matched.chances}`}</td>
            <td>{r.peers === null ? "None" : percent(r.peers)}</td>
            <td>{r.hits} of {r.chances}</td>
          </tr>,
          <tr key={`${r.key}-samples`} className="samples">
            <td colSpan={4}>Compared: {sizes(r.matched, unit)}. Others: {sizes(r.others, unit)}.</td>
          </tr>,
        ])}
      </tbody>
    </table>
  );
}

function link(test: MirrorTest) {
  if (test.weakest > 0) return "Earlier and later results are linked across teams, and teams that trailed still did.";
  if (test.low > 0) return "Earlier and later results are linked across teams, but not firmly enough to call a weakness lasting.";
  if (test.high < 0) return "Teams that did worse earlier tended to do better later.";
  return "There is no clear link between earlier and later results across teams.";
}

function lasting(test: MirrorTest, unit: string) {
  return `Does it last? The ${test.worstTeams} lowest-ranked of ${test.teams} teams were ${versus(test.worstEarlier)} in earlier matches, and ${versus(test.worstLater)} in later ones. ${link(test)} All ${test.teams} teams: ${sizes(test.earlier, unit)} earlier, and ${sizes(test.later, unit)} later. ${leagueNote(test.leagues)} This is exploratory: the same later matches helped pick these measures.`;
}

function Metric({ data, map, open, onOpen, tests, rule, narrow }: {
  data: MirrorMetric; map: string; open: boolean; onOpen: () => void; tests: [League, MirrorTest | undefined][]; rule: string; narrow: boolean;
}) {
  const words = NAMES[data.metric];
  const unit = data.metric === "unused" ? "ability" : "death";
  return (
    <li>
      <button type="button" className="mirror-head" aria-expanded={open} onClick={onOpen}>
        <h3>{words.title}</h3>
        <span className={`verdict is-${data.everywhere.verdict}`}>{VERDICTS[data.everywhere.verdict]}</span>
      </button>
      <Row label="All maps" data={data.everywhere} unit={unit} />
      <Row label={capital(map)} data={data.here} unit={unit} />
      {open && (
        <div className="mirror-more">
          <p>{rule}</p>
          {data.people.length > 0 && (
            <Breakdown caption={`By player on ${capital(map)}`} head="Player" unit={unit}
              rows={data.people.map((p) => ({ ...p, key: p.player }))} />
          )}
          {data.abilities.length > 0 && (
            <Breakdown caption={`Abilities lost most on ${capital(map)}, compared with others`} head="Ability" unit={unit}
              rows={data.abilities.map((a) => ({ ...a, key: a.ability, name: a.ability }))} />
          )}
          {narrow && <p className="note"><strong>Not tested with a player, agent, patch or lineup selected.</strong> The check below covers whole teams.</p>}
          {tests.length > 0 && <p className="note">The check covers all maps and both sides together, not {capital(map)} alone.</p>}
          {tests.map(([league, test]) => (
            <p className="note" key={league}>
              {test ? lasting(test, unit) : `Does it last? There is no check on later ${league} matches for this data yet.`}
            </p>
          ))}
        </div>
      )}
    </li>
  );
}

export function MirrorView({ filters, shape, team }: {
  filters: Record<string, string | undefined>; shape: MapShape; team: string;
}) {
  const { data, error } = useApi<Mirror>(apiUrl("mirror", filters));
  const [picked, setPicked] = useState<MirrorMetric["metric"] | null>(null);
  const metrics = [...(data?.metrics ?? [])].sort(
    (a, b) => ORDER.indexOf(a.everywhere.verdict) - ORDER.indexOf(b.everywhere.verdict),
  );
  const current = metrics.find((m) => m.metric === picked) ?? metrics[0];
  const worse = metrics.filter((m) => m.everywhere.verdict === "worse");
  const rules: Record<MirrorMetric["metric"], string> = {
    untraded: `Killed by an enemy, and no teammate killed that enemy within ${data?.tradeSeconds ?? 5} seconds.`,
    early: `Died in the first ${data?.earlySeconds ?? 20} seconds after the barriers dropped, for any reason.`,
    unused: "Held when the barriers dropped and never cast in a round the player died in. Players revived after their last death are left out. Only abilities that come one at a time are counted.",
  };

  return (
    <div className="split">
      <Board
        shape={shape} heat={current?.heat ?? []} heatSize={data?.heatSize ?? 250}
        heatLabel={current ? NAMES[current.metric].heat : "Rounds"}
      />
      <section aria-live="polite">
        <h2>What to fix first</h2>
        {error && <p className="note">The mirror didn't load. {error}. Check that the Tells server is running.</p>}
        {!data && !error && <p className="note">Comparing with other teams</p>}
        {data && (
          <>
            <p className="lead">
              {worse.length > 0
                ? `${team} does worse than other teams on ${worse.map((m) => NAMES[m.metric].title.toLowerCase()).join(" and ")}.`
                : `Nothing here is clearly worse than other teams for ${team}.`}{" "}
              Others are teams in the same league, on the same maps and sides.
            </p>
            <p className="key">
              <span><i className="key-expected" />{team}</span>
              <span><i className="key-others" />Other teams</span>
            </p>
            <ol className="reads">
              {metrics.map((m) => (
                <Metric key={m.metric} data={m} map={shape.map} open={m === current} onOpen={() => setPicked(m.metric)}
                  tests={data.leagues.map((l) => [l, data.test?.metrics[m.metric]?.[l]])} rule={rules[m.metric]} narrow={narrowed(filters)} />
              ))}
            </ol>
          </>
        )}
      </section>
    </div>
  );
}
