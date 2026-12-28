import { useState } from "react";
import { apiUrl, useApi } from "./api";
import type { Holder, MapShape, OperatorProfile, Phase } from "./api";
import { Board } from "./Board";
import { capital, percent, plural, sideName } from "./format";

const PHASE_NAMES = ["First 20s", "20 to 40s", "After 40s"];
const THIN = 30;

type Filters = Record<string, string | undefined>;
type Person = { player: string; name: string; side: string; rounds: number; won: number; agents: string[]; phases: Phase[] };

function peopleOf(holders: Holder[], phases: Phase[]) {
  const people = new Map<string, Person>();
  for (const h of holders) {
    const key = `${h.player}|${h.side}`;
    const person = people.get(key) ?? {
      player: h.player, name: h.name, side: h.side, rounds: 0, won: 0, agents: [],
      phases: phases.filter((p) => p.player === h.player && p.side === h.side),
    };
    person.rounds += h.rounds;
    person.won += h.won * h.rounds;
    if (!person.agents.includes(h.agent)) person.agents.push(h.agent);
    people.set(key, person);
  }
  return [...people.values()].sort((a, b) => b.rounds - a.rounds);
}

function PhaseBars({ phases }: { phases: Phase[] }) {
  return (
    <div className="phases">
      {PHASE_NAMES.map((name, i) => {
        const p = phases.find((x) => x.phase === i);
        const share = p && p.rounds ? p.forward / p.rounds : 0;
        return (
          <div key={name} className="phase">
            <span>{name}</span>
            <span className="phase-track"><i style={{ width: percent(share) }} /></span>
            <span className="phase-count">{p ? `${p.forward} of ${p.rounds}` : "No rounds"}</span>
          </div>
        );
      })}
    </div>
  );
}

export function OperatorView({ filters, weapons, shape, weapon, onWeapon }: {
  filters: Filters; weapons: string[]; shape: MapShape; weapon: string; onWeapon: (weapon: string) => void;
}) {
  const [phase, setPhase] = useState(0);
  const { data, error } = useApi<OperatorProfile>(apiUrl("operator", { ...filters, weapon }));
  const people = data ? peopleOf(data.holders, data.phases) : [];
  const carry = data?.carry;

  return (
    <>
      <div className="switch" role="group" aria-label="Weapon">
        {weapons.map((w) => (
          <button key={w} type="button" aria-pressed={w === weapon} onClick={() => onWeapon(w)}>{w}</button>
        ))}
      </div>
      <div className="split">
        <div>
          <Board
            shape={shape} heat={data?.heat.filter((c) => c.phase === phase) ?? []} heatSize={data?.heatSize ?? 250}
            heatLabel={`Rounds with the ${weapon} here`}
          />
          <div className="switch is-small" role="group" aria-label="Time in the round">
            {PHASE_NAMES.map((name, i) => (
              <button key={name} type="button" aria-pressed={i === phase} onClick={() => setPhase(i)}>{name}</button>
            ))}
          </div>
        </div>
        <section aria-live="polite">
          <h2>Who holds the {weapon}</h2>
          {error && <p className="note">The profile didn't load. {error}. Check that the Tells server is running.</p>}
          {!data && !error && <p className="note">Following the {weapon}</p>}
          {carry && carry.held === 0 && (
            <p className="note">Nobody starts a round with the {weapon} in {plural(carry.rounds, "round")}. Try another weapon or side.</p>
          )}
          {carry && carry.held > 0 && (
            <p className="lead">
              The team has one in {carry.held} of {carry.rounds} rounds ({percent(carry.held / carry.rounds)}). More than one player holds
              it in {carry.shared_games} of the {plural(carry.games, "map")} where it appears.
            </p>
          )}
          <ol className="holders">
            {people.map((p) => (
              <li key={`${p.player}|${p.side}`}>
                <h3>{p.name}</h3>
                <p>
                  {plural(p.rounds, `${sideName(p.side)} round`)} on {p.agents.map(capital).join(", ")}, won {percent(p.won / p.rounds)}
                  {p.rounds < THIN && <em>Small sample</em>}
                </p>
                <PhaseBars phases={p.phases} />
              </li>
            ))}
          </ol>
          {people.length > 0 && (
            <p className="note">
              Bars show rounds spent forward: seen at least twice in that window in spots where at least 35% of 50 or more position
              updates in the first 20 seconds came from the other side.
            </p>
          )}
        </section>
      </div>
    </>
  );
}
