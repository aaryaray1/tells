import { useState } from "react";
import { apiUrl, useApi } from "./api";
import type { Brief, Comparison, Counts, MapShape, Mirror, MirrorMetric, MirrorTest } from "./api";
import { Board } from "./Board";
import { capital, leagueNote, percent, plural } from "./format";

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
  `${plural(c.chances, unit, unit === "ability" ? "abilities" : `${unit}s`)}, ${plural(c.rounds, "round")}, ${plural(c.maps, "map")}`;

function Row({ label, data, unit }: { label: string; data: Comparison; unit: string }) {
  if (data.rate === null) return <p className="note">{label}: no rounds.</p>;
  const partial = data.peers !== null && data.matched < data.chances;
  return (
    <div className="mirror-row">
      <span>{label}</span>
      <span className="read-track">
        <i style={{ width: percent(data.rate) }} />
        {data.peers !== null && <span className="bar-others" style={{ left: percent(data.peers) }} />}
      </span>
      <span className="read-count"><b>{percent(data.rate)}</b> {data.hits} of {data.chances}</span>
      <small>
        {VERDICTS[data.verdict]}. This team: {sizes(data, unit)}.{" "}
        {data.peers === null
          ? "No other team in this league to compare with."
          : `Others ${percent(data.peers)}, matched to this team's mix, from ${sizes(data.others, unit)}.`}
        {partial && ` Compared on ${data.matched} of ${data.chances}, where this team is at ${percent(data.matchedRate ?? 0)}.`}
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
      <thead><tr><th>{head}</th><th>This team</th><th>Others</th><th>Others' sample</th></tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.key}>
            <td>{r.name}</td><td>{r.hits} of {r.chances}, {plural(r.maps, "map")}</td>
            <td>{r.peers === null ? "None" : percent(r.peers)}</td><td>{sizes(r.others, unit)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function lasting(test: MirrorTest) {
  return `Does it last? The ${test.worstTeams} lowest-ranked of ${test.teams} teams were ${versus(test.worstEarlier)} in earlier matches, and ${versus(test.worstLater)} in later ones. ${test.low > 0 ? "Earlier and later results are linked across teams." : "There is no clear link between earlier and later results across teams."} ${leagueNote(test.leagues)} This is exploratory: the same later matches helped pick these measures.`;
}

function Metric({ data, map, open, onOpen, test, rule }: {
  data: MirrorMetric; map: string; open: boolean; onOpen: () => void; test?: MirrorTest | null; rule: string;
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
          {test && <p className="note">{lasting(test)}</p>}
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
    unused: "Held when the barriers dropped and not cast before the player's last death of the round. Only abilities that come one at a time are counted.",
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
                  test={data.test?.metrics[m.metric]} rule={rules[m.metric]} />
              ))}
            </ol>
          </>
        )}
      </section>
    </div>
  );
}
