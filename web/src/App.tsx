import { useEffect, useState } from "react";
import { AnswerView } from "./AnswerView";
import { BriefView } from "./BriefView";
import { apiUrl, useApi } from "./api";
import type { Choice, Choices, MapShape, Options, Sample } from "./api";
import { capital, dates, plural, sideName } from "./format";
import { MirrorView } from "./MirrorView";
import { OperatorView } from "./OperatorView";
import { SiteView } from "./SiteView";
import { UtilityView } from "./UtilityView";

const START = { team: "1079", us: "79", map: "lotus", side: "defender", view: "brief", kind: "placeable", weapon: "Operator" };
const NARROW = ["player", "agent", "patch", "composition"] as const;
const NARROW_NAMES = { player: "Player", agent: "Agent", patch: "Patch", composition: "Lineup" };

type State = Record<string, string | undefined>;

const readUrl = (): State => ({ ...START, ...Object.fromEntries(new URLSearchParams(window.location.search)) });

function demoTeams(picked: State, options: Options): State {
  const [first, second] = options.teams;
  const known = (id?: string) => options.teams.some((t) => t.id === id);
  return { team: known(picked.team) ? picked.team : first?.id, us: known(picked.us) ? picked.us : second?.id };
}

function Select(props: { label: string; value?: string; options: Choice[]; any?: string; onChange: (value?: string) => void }) {
  const { label, value, options, any, onChange } = props;
  return (
    <label className="field">
      <span>{label}</span>
      <select value={value ?? ""} onChange={(e) => onChange(e.target.value || undefined)}>
        {any && <option value="">{any}</option>}
        {options.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
      </select>
    </label>
  );
}

export function App() {
  const [picked, setState] = useState<State>(readUrl);
  const { data: options, error } = useApi<Options>(apiUrl("options"));
  const state = options?.madeUp ? { ...picked, ...demoTeams(picked, options) } : picked;
  const slot = state.view === "mirror" ? "us" : "team";
  const teamId = state[slot];
  const team = options?.teams.find((t) => t.id === teamId);
  const attackOnly = state.view === "sites" || state.view === "answers";
  const usName = options?.teams.find((t) => t.id === state.us)?.name ?? "Your team";
  const whole = state.view === "brief";
  const side = whole ? undefined : attackOnly ? "attacker" : state.side || undefined;
  const filters: State = whole ? { team: teamId, map: state.map } : {
    team: teamId, map: state.map, side,
    player: state.player, agent: state.agent, patch: state.patch, composition: state.composition,
  };
  const { data: shape } = useApi<MapShape>(state.map ? apiUrl(`maps/${state.map}`) : null);
  const { data: choices } = useApi<Choices>(apiUrl("choices", { team: teamId, map: state.map, side }));
  const { data: utility } = useApi<{ sample: Sample }>(apiUrl("sample", filters));

  useEffect(() => {
    const used = Object.entries(state).filter(([, v]) => v !== undefined) as [string, string][];
    window.history.replaceState(null, "", `?${new URLSearchParams(used)}`);
  }, [JSON.stringify(state)]);

  const set = (change: State) => setState((now) => ({ ...now, ...change }));
  const clear = { player: undefined, agent: undefined, patch: undefined, composition: undefined };
  const playable = options?.maps.filter((m) => team?.maps.includes(m.map) || m.map === state.map) ?? [];
  const show = (view: string) => set((view === "mirror") === (state.view === "mirror") ? { view } : { ...clear, view });

  function changeTeam(id?: string) {
    const next = options?.teams.find((t) => t.id === id);
    const maps = options?.maps.filter((m) => next?.maps.includes(m.map)) ?? [];
    set({ ...clear, [slot]: id, map: maps.some((m) => m.map === state.map) ? state.map : maps[0]?.map });
  }

  if (error) return <main className="page"><h1>Tells can't reach its data</h1><p>{error}. Start the Tells server, then reload.</p></main>;
  if (!options) return <main className="page"><p className="note">Opening the match database</p></main>;

  const sample = utility?.sample;
  return (
    <main className="page">
      {options.madeUp && <p className="made-up">Demo. These teams, players, matches and floor plans are made up.</p>}
      <header className="top">
        <span className="brand">Tells</span>
        <nav aria-label="Views">
          <button type="button" aria-pressed={whole} onClick={() => show("brief")}>Brief</button>
          <button type="button" aria-pressed={state.view === "utility"} onClick={() => show("utility")}>Utility</button>
          <button type="button" aria-pressed={state.view === "operator"} onClick={() => show("operator")}>Weapons</button>
          <button type="button" aria-pressed={state.view === "sites"} onClick={() => show("sites")}>Site reads</button>
          <button type="button" aria-pressed={state.view === "answers"} onClick={() => show("answers")}>Answer it</button>
          <button type="button" aria-pressed={state.view === "mirror"} onClick={() => show("mirror")}>Mirror</button>
        </nav>
      </header>
      <div className="title">
        <h1>{team?.name ?? "Pick a team"} on {capital(state.map ?? "")}{side ? `, ${sideName(side)}` : ""}</h1>
        {sample && <p>{plural(sample.rounds, "round")} from {plural(sample.maps, "map")}{sample.rounds > 0 && `, ${dates(sample)}`}</p>}
      </div>
      <div className="filters">
        <Select label="Team" value={teamId} onChange={changeTeam}
          options={options.teams.map((t) => ({ id: t.id, name: `${t.name} (${t.latest.slice(0, 7)})`, rounds: t.rounds }))} />
        <Select label="Map" value={state.map} onChange={(map) => set({ ...clear, map })}
          options={playable.map((m) => ({ id: m.map, name: capital(m.map), rounds: m.rounds }))} />
        {!attackOnly && !whole && (
          <Select label="Side" value={state.side} any="Both" onChange={(side) => set({ ...clear, side: side ?? "" })}
            options={[{ id: "defender", name: "Defense", rounds: 0 }, { id: "attacker", name: "Attack", rounds: 0 }]} />
        )}
        {(state.view === "answers" || whole) && (
          <Select label="Your team" value={state.us} onChange={(us) => set({ us })}
            options={options.teams.map((t) => ({ id: t.id, name: `${t.name} (${t.latest.slice(0, 7)})`, rounds: t.rounds }))} />
        )}
        {!whole && NARROW.map((name) => (
          <Select key={name} label={NARROW_NAMES[name]} value={state[name]} any="Any" onChange={(value) => set({ [name]: value })}
            options={(choices?.[name] ?? []).map((c) => ({ ...c, name: `${name === "player" ? c.name : capital(c.name)} (${c.rounds})` }))} />
        ))}
      </div>
      {!shape ? <p className="note">Drawing the map</p> : state.view === "operator" ? (
        <OperatorView filters={filters} weapons={options.weapons} shape={shape} weapon={state.weapon ?? "Operator"}
          onWeapon={(weapon) => set({ weapon })} />
      ) : whole ? (
        <BriefView team={teamId} map={state.map} us={state.us ?? START.us} teamName={team?.name ?? "this team"} usName={usName} shape={shape} />
      ) : state.view === "sites" ? (
        <SiteView filters={filters} shape={shape} />
      ) : state.view === "answers" ? (
        <AnswerView filters={filters} shape={shape} us={state.us ?? START.us} usName={usName} />
      ) : state.view === "mirror" ? (
        <MirrorView filters={filters} shape={shape} team={team?.name ?? "This team"} />
      ) : (
        <UtilityView filters={filters} kinds={options.kinds} shape={shape} kind={state.kind ?? "placeable"}
          onKind={(kind) => set({ kind })} />
      )}
    </main>
  );
}
