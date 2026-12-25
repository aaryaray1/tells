import { useState } from "react";
import { apiUrl, useApi } from "./api";
import type { Comparison, MapShape, Mirror, MirrorMetric, MirrorTest } from "./api";
import { Board } from "./Board";
import { capital, percent, plural } from "./format";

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

function Row({ label, data }: { label: string; data: Comparison }) {
  if (data.rate === null || data.peers === null) return <p className="note">{label}: no rounds.</p>;
  return (
    <div className="mirror-row">
      <span>{label}</span>
      <span className="read-track">
        <i style={{ width: percent(data.rate) }} />
        <span className="bar-others" style={{ left: percent(data.peers) }} />
      </span>
      <span className="read-count"><b>{percent(data.rate)}</b> {data.hits} of {data.chances}</span>
      <small>{VERDICTS[data.verdict]}. Others {percent(data.peers)}. Over {plural(data.maps, "map")}</small>
    </div>
  );
}

function lasting(test: MirrorTest, leagues: string[]) {
  const later = test.worstLater <= 0 ? "no worse than others" : `${points(test.worstLater)} worse`;
  return `Does it last? The ${test.worstTeams} worst of ${test.teams} teams were ${points(test.worstEarlier)} worse than others in earlier matches, and ${later} in later ones. Checked on ${leagues.join(" and ")} teams only.`;
}

function Metric({ data, map, open, onOpen, test, leagues, rule }: {
  data: MirrorMetric; map: string; open: boolean; onOpen: () => void; test?: MirrorTest | null; leagues: string[]; rule: string;
}) {
  const words = NAMES[data.metric];
  return (
    <li>
      <button type="button" className="mirror-head" aria-expanded={open} onClick={onOpen}>
        <h3>{words.title}</h3>
        <span className={`verdict is-${data.everywhere.verdict}`}>{VERDICTS[data.everywhere.verdict]}</span>
      </button>
      <Row label="All maps" data={data.everywhere} />
      <Row label={capital(map)} data={data.here} />
      {open && (
        <div className="mirror-more">
          <p>{rule}</p>
          {data.people.length > 0 && (
            <table className="evidence">
              <caption>By player on {capital(map)}</caption>
              <thead><tr><th>Player</th><th>Seen</th><th>Other teams</th></tr></thead>
              <tbody>
                {data.people.map((p) => (
                  <tr key={p.player}><td>{p.name}</td><td>{p.hits} of {p.chances}</td><td>{percent(p.peers)}</td></tr>
                ))}
              </tbody>
            </table>
          )}
          {data.abilities.length > 0 && (
            <table className="evidence">
              <caption>Abilities lost most often, compared with others</caption>
              <thead><tr><th>Ability</th><th>Never used</th><th>Others</th></tr></thead>
              <tbody>
                {data.abilities.map((a) => (
                  <tr key={a.ability}><td>{a.ability}</td><td>{a.hits} of {a.chances}</td><td>{percent(a.peers)}</td></tr>
                ))}
              </tbody>
            </table>
          )}
          {test && <p className="note">{lasting(test, leagues)}</p>}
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
    untraded: `No teammate killed the killer within ${data?.tradeSeconds ?? 5} seconds.`,
    early: `Killed in the first ${data?.earlySeconds ?? 20} seconds after the barriers drop.`,
    unused: "Held when the barriers dropped and not cast before dying. Only abilities bought as a single charge are counted.",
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
                  test={data.test?.metrics[m.metric]} leagues={data.test?.leagues ?? []} rule={rules[m.metric]} />
              ))}
            </ol>
          </>
        )}
      </section>
    </div>
  );
}
