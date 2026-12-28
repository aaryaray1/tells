import { apiUrl, useApi } from "./api";
import type { BriefHabit, BriefOperator, BriefReport, BriefSide, Check, Direction, MapShape, SmokeRead } from "./api";
import { Board } from "./Board";
import { capital, castTime, findingKey, percent, plural, sideName } from "./format";

const PHASES = ["in the first 20s", "from 20 to 40s", "after 40s"];
const PARTS: Record<string, string> = {
  placeable: "Traps and placeables", recon: "Recon", smoke: "Smokes", stall: "Stall", flash: "Flashes",
  sites: "Where the attack goes", smokes: "First smoke reads",
  untraded: "Untraded deaths", early: "Early deaths", unused: "Utility lost at death",
};
const FIXES = {
  untraded: ["Trade more deaths", "deaths nobody traded within 5 seconds"],
  early: ["Survive the first 20 seconds", "deaths came in the first 20 seconds"],
  unused: ["Use utility before you die", "single-use abilities were still unused at death"],
} as const;
const REASONS: Record<Check["part"], string> = {
  habits: "on later matches, it didn't clearly beat both the player's past rate and other players' rate",
  sites: "on later matches, it didn't clearly beat naming the map's most common site",
  smokes: "on later matches, it didn't clearly beat naming the map's most common site",
  fixes: "teams that trailed others here earlier weren't clearly behind later, or earlier results didn't predict later ones",
};

const NOTES: Record<BriefReport["notes"][number], (report: BriefReport) => string> = {
  unlabelled: () => "Site and smoke reads need the plant sites marked on the map, and this one isn't marked yet.",
  sites: (r) => `The site forecast isn't printed here. It needs a passed check in this team's league and ${r.minPeers} rounds by other teams after the same start.`,
  smokes: () => "No first smoke read is printed. None had enough plants behind it, or this team's own plants went against it.",
};

function HabitLine({ finding: f, rank }: { finding: BriefHabit; rank: number }) {
  return (
    <li>
      <span className="habit-rank">{rank}</span>
      <p>
        <strong>{f.name}</strong> ({capital(f.agent)}) casts {f.abilityName} from spot {rank}, usually {castTime(f.time)}.{" "}
        <b>
          {f.expected === null ? `Did it in ${f.hits} of ${plural(f.rounds, `${sideName(f.side)} round`)} on ${capital(f.agent)}.` : `Expect it in ${percent(f.expected)} of their ${sideName(f.side)} rounds on ${capital(f.agent)}.`}
        </b>
        <small>
          {f.expected === null ? "On record, not a forecast" : `Seen in ${f.hits} of ${plural(f.rounds, `${sideName(f.side)} round`)} on ${capital(f.agent)}`}, over{" "}
          {plural(f.maps, "map")}. Others on this agent: {percent(f.others)} ({f.peers.hits} of{" "}
          {f.peers.rounds}, {plural(f.peers.maps, "map")}).
        </small>
      </p>
    </li>
  );
}

function OperatorLine({ data, side, least }: { data: BriefOperator; side: string; least: number }) {
  if (!data.main) {
    return (
      <p>
        Operator: too few rounds to describe. They had one in {data.held} of {data.rounds} {sideName(side)} rounds over {plural(data.sideMaps, "map")}, and we ask for {least}.
      </p>
    );
  }
  const forward = data.main.phases.filter((p) => p.rounds > 0)
    .map((p) => `${percent(p.forward / p.rounds)} ${PHASES[p.phase]} (${p.forward} of ${plural(p.rounds, "round")}, ${plural(p.maps, "map")})`);
  return (
    <p>
      <strong>{data.main.name}</strong> is the main Operator player, with {data.main.rounds} of the team's {data.held} Operator rounds, over {plural(data.main.maps, "map")}.{" "}
      {forward.length > 0 ? `Share of rounds seen forward: ${forward.join(", ")}.` : "The data has no positions for those rounds."}
      <small>All maps: {data.rounds} {sideName(side)} rounds over {plural(data.sideMaps, "map")}. An Operator in {plural(data.held, "round")}, over {plural(data.maps, "map")}. Forward means two recorded
        positions in spots where at least 35% of 50 or more early position updates came from the other side. Each share counts rounds with at least one recorded position in that part of the round. This is their record, not a forecast.</small>
    </p>
  );
}

function DirectionLine({ data: d, at, from }: { data: Direction; at: number; from: number }) {
  const share = d.othersHits / d.othersRounds;
  return (
    <li>
      <span className="site-mark">{d.call ?? "?"}</span>
      <p>
        <strong>
          Most attackers nearest {d.lean} at {at}s:{" "}
          {d.call ? `if they plant, expect ${d.call}, ${percent(share)}.` : `too close to call. ${d.site} leads with ${percent(share)}.`}
        </strong>
        <small>
          Counts only plants {from}s or later. Other teams chose {d.site} for {d.othersHits} of {plural(d.othersRounds, "plant")} ({plural(d.othersMaps, "map")}). This team:{" "}
          {d.rounds === 0 ? "no plants" : `${d.hits} of ${d.rounds} (${plural(d.maps, "map")})`}.
          {d.against && <b> Careful: they chose {d.against.site} more often, {d.against.hits} of {d.rounds}.</b>}
        </small>
      </p>
    </li>
  );
}

function SmokeLine({ data: s, rank }: { data: SmokeRead; rank: number }) {
  return (
    <li>
      <span className="habit-rank">{rank}</span>
      <p>
        <strong>First smoke is {s.ability} from spot {rank} ({capital(s.agent)}): if they plant, expect {s.call}.</strong>
        <small>
          All {s.league} teams: {s.basis.right} of {plural(s.basis.known, "plant")} on {s.call}, from {plural(s.basis.rounds, "round")} with this smoke over{" "}
          {plural(s.basis.maps, "map")}. This team: {s.theirs.right} of {s.theirs.known}, from {plural(s.theirs.rounds, "round")} over {plural(s.theirs.maps, "map")}.
          {s.basis.planted > s.basis.known && ` ${plural(s.basis.planted - s.basis.known, "more plant")} had no readable site.`}
        </small>
      </p>
    </li>
  );
}

function Side({ title, side, data, shape, report, children, smokes = [] }: {
  title: string; side: string; data: BriefSide; shape: MapShape; report: BriefReport; children?: React.ReactNode; smokes?: SmokeRead[];
}) {
  const pins = [
    ...data.habits.map((f, i) => ({ key: findingKey(f), x: f.x, y: f.y, aim: f.aim, label: `Spot ${i + 1}: ${f.name}, ${f.abilityName}` })),
    ...smokes.map((s, i) => ({ key: `smoke-${i}`, x: s.x, y: s.y, aim: null, label: `Spot ${data.habits.length + i + 1}: first smoke, expect ${s.call}` })),
  ];
  return (
    <section className="brief-side">
      <h2>{title}</h2>
      <p className="note">{plural(data.sample.rounds, `${sideName(side)} round`)} on {capital(shape.map)}, over {plural(data.sample.maps, "map")}</p>
      <div className="brief-body">
        <Board shape={shape} heat={[]} heatSize={250} heatLabel={null} pins={pins} sites={report.centres} />
        <div>
          {data.habits.length > 0
            ? <ol className="brief-list">{data.habits.map((f, i) => <HabitLine key={findingKey(f)} finding={f} rank={i + 1} />)}</ol>
            : <p>No habit here is both more common than on other teams and expected in {percent(report.minExpected)} of rounds or more.</p>}
          {children}
          <OperatorLine data={data.operator} side={side} least={report.minHeld} />
        </div>
      </div>
    </section>
  );
}

const points = (gap: number) => (gap * 100).toFixed(1);

function proof(c: Check) {
  if (!c.test) return "";
  switch (c.part) {
    case "habits":
      return `${percent(c.test.gain ?? 0)} less error than past rates alone and ${percent(c.test.leagueGain ?? 0)} less than other players' rates, on the habits this page would have printed: ${plural(c.test.habits, "habit")}, ${plural(c.test.rounds, "player-round")} and ${plural(c.test.series, "series", "series")} on all maps. We changed how it mixes the two rates after seeing results on these matches`;
    case "sites": {
      const s = c.test.generalOverLeague;
      return s ? `right on ${s.right} of ${plural(s.rounds, "plant")} where this page would have named a site, against ${s.usual} for the most common site, over ${plural(s.series, "series", "series")} on all tested maps` : "";
    }
    case "smokes": {
      const s = c.test.brief;
      return s ? `right on ${s.right} of ${plural(s.known, "plant")} after reads this page would have printed, against ${s.usual} for the most common site, over ${plural(s.series, "series", "series")} on all maps. Exploratory, since we settled on smokes after seeing these matches` : "";
    }
    case "fixes": {
      const b = c.test.behind;
      return b ? `${plural(b.teams, "team")} that trailed others earlier still trailed by ${points(b.later)} points on average later (likely ${points(b.low)} to ${points(b.high)}), over ${c.name === "unused" ? plural(b.chances, "ability", "abilities") : plural(b.chances, "death")} in ${plural(b.rounds, "round")} and ${plural(b.series, "later series", "later series")}. Exploratory, since we picked the measure after seeing these matches` : "";
    }
  }
}

function LeftOut({ checks }: { checks: Check[] }) {
  const out = checks.filter((c) => c.status !== "held");
  const kept = checks.filter((c) => c.status === "held");
  const label = (c: Check) => `${PARTS[c.name]} (${c.league})`;
  const failed = (Object.keys(REASONS) as Check["part"][])
    .map((part) => ({ part, names: out.filter((c) => c.part === part && c.status === "failed").map(label) }))
    .filter((group) => group.names.length > 0);
  const untested = out.filter((c) => c.status === "untested").map(label);
  return (
    <section className="test">
      <h2>What passed, and what we left out</h2>
      <p>Forecasts and fixes are printed only if they passed a check on later matches in the same league. Other habits are printed as a record.</p>
      <ul className="brief-checks">
        {kept.map((c) => <li key={`${c.part}-${c.name}-${c.league}`}><strong>Passed:</strong> {label(c)}, {proof(c)}.</li>)}
        {failed.map((g) => <li key={g.part}><strong>Not used as a forecast:</strong> {g.names.join(", ")}. Reason: {REASONS[g.part]}.</li>)}
        {untested.length > 0 && <li><strong>Not tested, or too few later matches:</strong> {untested.join(", ")}.</li>}
      </ul>
    </section>
  );
}

export function BriefView({ team, map, us, teamName, usName, shape }: {
  team?: string; map?: string; us: string; teamName: string; usName: string; shape: MapShape;
}) {
  const { data, error } = useApi<BriefReport>(apiUrl("brief", { team, map, us }));
  if (error) return <p className="note">The brief didn't load. {error}.</p>;
  if (!data) return <p className="note">Writing the brief</p>;
  const { defender, attacker } = data.sides;
  return (
    <div className="brief">
      <button type="button" className="print" onClick={() => window.print()}>Print this page</button>
      <Side title={`When ${teamName} defend`} side="defender" data={defender} shape={shape} report={data} />
      <Side title={`When ${teamName} attack`} side="attacker" data={attacker} shape={shape} report={data} smokes={attacker.smokes}>
        {(attacker.sites.length > 0 || attacker.smokes.length > 0) && (
          <ol className="brief-list">
            {attacker.sites.map((d) => <DirectionLine key={d.lean} data={d} at={data.at} from={data.plantFrom} />)}
            {attacker.smokes.map((s, i) => <SmokeLine key={i} data={s} rank={attacker.habits.length + i + 1} />)}
          </ol>
        )}
        {data.notes.map((n) => <p className="note" key={n}>{NOTES[n](data)}</p>)}
      </Side>
      <section className="brief-side">
        <h2>What {usName} should fix first</h2>
        {data.fixes.length === 0 && <p>Nothing here is both clearly worse than other teams and likely to last.</p>}
        <ol className="brief-list">
          {data.fixes.map((f, i) => (
            <li key={f.metric}>
              <span className="habit-rank">{i + 1}</span>
              <p>
                <strong>{FIXES[f.metric][0]}.</strong> {f.matched.hits} of {f.matched.chances} {FIXES[f.metric][1]} ({percent(f.matched.rate ?? 0)}). Other
                teams: {percent(f.peers)}.
                <small>
                  All maps, both sides: {plural(f.matched.rounds, "round")}, {plural(f.matched.maps, "map")}. Others, matched to the same maps and
                  sides: {f.others.hits} of {f.others.chances} before matching, {plural(f.others.rounds, "round")}, {plural(f.others.maps, "map")}.
                </small>
              </p>
            </li>
          ))}
        </ol>
      </section>
      <LeftOut checks={data.checks} />
    </div>
  );
}
