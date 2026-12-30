import { useEffect, useState } from "react";

export type Side = "attacker" | "defender";
export type League = "VCT" | "Game Changers";
export type Cutoffs = Partial<Record<League, string>>;
export type Sample = { rounds: number; maps: number; first: string | null; last: string | null };
export type Cell = { cx: number; cy: number; rounds: number };
export type Choice = { id: string; name: string; rounds: number };

export type Options = {
  madeUp: boolean;
  teams: { id: string; name: string; rounds: number; maps: string[]; latest: string }[];
  maps: { map: string; rounds: number }[];
  kinds: string[];
  weapons: string[];
};

export type Choices = Record<"player" | "agent" | "patch" | "composition", Choice[]>;

export type MapShape = { map: string; path: string; left: number; top: number; right: number; bottom: number };

export type Finding = {
  player: string;
  name: string;
  agent: string;
  side: Side;
  league: League;
  ability: string;
  abilityName: string;
  kind: string;
  x: number;
  y: number;
  aim: [number, number] | null;
  time: number;
  cell: [number, number];
  hits: number;
  rounds: number;
  maps: number;
  rate: number;
  low: number;
  high: number;
  others: number;
  peers: { hits: number; rounds: number; maps: number };
  expected: number;
  edge: number;
};

export type Uncompared = Omit<Finding, "others" | "expected" | "edge"> & { others: null; expected: null; edge: null };

export type HabitTest = {
  habits: number;
  players: number;
  rounds: number;
  series: number;
  raw: number;
  league: number;
  blend: number;
  gain: number | null;
  low: number;
  high: number;
  leagueGain: number | null;
  leagueLow: number;
  leagueHigh: number;
};

export type Utility = {
  leagues: League[];
  test: { cutoffs: Cutoffs; kinds: Record<string, Partial<Record<League, HabitTest>>> } | null;
  sample: Sample;
  findings: (Finding | Uncompared)[];
  uncompared: number;
  leastPeers: number;
  heat: Cell[];
  heatSize: number;
};

export type Holder = { player: string; name: string; agent: string; side: Side; rounds: number; won: number; maps: number };
export type Phase = { player: string; side: Side; phase: number; rounds: number; maps: number; forward: number };

export type OperatorProfile = {
  sample: Sample;
  holders: Holder[];
  phases: Phase[];
  heat: (Cell & { phase: number })[];
  heatSize: number;
  phaseBounds: [number, number][];
  carry: { rounds: number; held: number; games: number; shared_games: number };
};

export type SiteShare = { site: string; hits: number; othersHits: number; others: number | null };
export type Lean = { lean: string; rounds: number; maps: number; othersRounds: number; othersMaps: number; sites: SiteShare[] };
export type Method = "league" | "team" | "lean" | "general" | "table" | "model";
export type SiteScore = Record<Method | "rounds" | "series" | "withPeers", number> & { correct: Record<Method, number>; leagues?: string[] };

export type SiteTest = {
  overall: SiteScore;
  maps: Record<string, SiteScore>;
  generalOverLeague: (Gap & { rounds: number; series: number; right: number; usual: number; maps: Record<string, number> }) | null;
  tableOverGeneral: Gap;
};

export type SiteReads = {
  sample: Sample;
  leagues: League[];
  at: number;
  sites: string[];
  planted: number;
  readable: number;
  mix: { site: string; rounds: number }[];
  leans: Lean[];
  heat: Record<string, Cell[]>;
  heatSize: number;
  centres: Record<string, [number, number]>;
  test: { cutoffs: Cutoffs; leagues: Partial<Record<League, SiteTest>> } | null;
};

export type Counts = { hits: number; chances: number; rounds: number; maps: number; series: number; rate: number | null };
export type Brief = Counts & { matched: Counts; peers: number | null; others: Counts };

export type Comparison = Brief & {
  low: number | null;
  high: number | null;
  verdict: "worse" | "better" | "level" | "thin";
};

export type MirrorMetric = {
  metric: "untraded" | "early" | "unused";
  here: Comparison;
  everywhere: Comparison;
  people: (Brief & { player: string; name: string })[];
  heat: Cell[];
  abilities: (Brief & { ability: string })[];
};

export type MirrorTest = {
  leagues?: string[];
  earlier: Counts;
  later: Counts;
  teams: number;
  correlation: number;
  low: number;
  high: number;
  weakest: number;
  worstTeams: number;
  worstEarlier: number;
  worstLater: number;
  behind: { teams: number; series: number; rounds: number; chances: number; earlier: number; later: number; low: number; high: number } | null;
};

export type Mirror = {
  sample: Sample;
  leagues: League[];
  metrics: MirrorMetric[];
  heatSize: number;
  tradeSeconds: number;
  earlySeconds: number;
  test: { cutoffs: Cutoffs; metrics: Record<MirrorMetric["metric"], Partial<Record<League, MirrorTest>>> } | null;
};

export type Tally = { rounds: number; maps: number; series: number };
export type Plants = Tally & { planted: number; known: number; right: number };
export type Won = Tally & { held: number };
export type Gap = { gain: number; low: number; high: number };
export type MapGap = Gap & { chosen: Tally; rest: Tally };
export type Accuracy = { known: number; series: number; right: number; usual: number };
export type Movement = Record<"joined" | "stayed", Won>;
export type Readiness = Record<"few" | "ready" | "many", Won>;

export type Answer = {
  ability: string;
  agent: string;
  league: League;
  cell: [number, number];
  x: number;
  y: number;
  time: number;
  call: string;
  breaks: boolean;
  basis: Plants;
  theirs: Plants;
  others: Plants;
  warning: number | null;
  spot: Readiness;
  backed: boolean;
  ours: Readiness;
  evidence: {
    series: string; session: number; game: string; round: number; date: string; opponent: string | null; name: string;
    time: number; site: string | null; plant: number | null; held: boolean;
  }[];
};

export type AnswerTest = Plants & {
  all: Accuracy;
  early: Accuracy;
  overUsual: Gap;
  readiness: Readiness;
  readyGap: MapGap | null;
  moved: Movement;
  movedGap: MapGap | null;
  brief: (Accuracy & Gap & { maps: Record<string, number> }) | null;
};

export type Answers = {
  sample: Sample;
  answers: Answer[];
  leagues: League[];
  centres: Record<string, [number, number]>;
  league: Readiness;
  moved: Movement;
  ours: Readiness;
  heat: Cell[];
  heatSize: number;
  reactSeconds: number;
  minPlants: number;
  minShare: number;
  test: { cutoffs: Cutoffs; leagues: Partial<Record<League, AnswerTest>> } | null;
};

export type Check = { name: string; league: League; status: "held" | "failed" | "untested" } & (
  | { part: "habits"; test: HabitTest | null }
  | { part: "sites"; test: SiteTest | null }
  | { part: "smokes"; test: AnswerTest | null }
  | { part: "fixes"; test: MirrorTest | null }
);

export type BriefOperator = {
  rounds: number;
  held: number;
  maps: number;
  sideMaps: number;
  main: {
    player: string; name: string; rounds: number; maps: number;
    phases: { phase: number; rounds: number; maps: number; forward: number }[];
  } | null;
};

export type Direction = {
  against: { site: string; hits: number } | null;
  lean: string; site: string; call: string | null; hits: number; rounds: number; maps: number; othersHits: number; othersRounds: number; othersMaps: number;
};

export type SmokeRead = Pick<Answer, "ability" | "agent" | "league" | "x" | "y" | "time" | "call" | "basis" | "theirs">;

export type BriefHabit = Omit<Finding, "expected"> & { forecast: boolean; expected: number | null };

export type BriefSide = { sample: Sample; habits: BriefHabit[]; operator: BriefOperator };

export type BriefReport = {
  leagues: League[];
  ourLeagues: League[];
  sides: { defender: BriefSide; attacker: BriefSide & { sites: Direction[]; smokes: SmokeRead[] } };
  fixes: { metric: MirrorMetric["metric"]; matched: Counts; others: Counts; peers: number }[];
  checks: Check[];
  notes: ("unlabelled" | "sites" | "smokes")[];
  minHeld: number;
  minExpected: number;
  minPeers: number;
  plantFrom: number;
  at: number;
  centres: Record<string, [number, number]>;
};

export type EvidenceRow = {
  series: string;
  session: number;
  game: number;
  round: number;
  date: string;
  event: string | null;
  opponent: string | null;
  won: boolean;
  time: number;
};

type Params = Record<string, string | string[] | number | undefined>;

export function apiUrl(path: string, params: Params = {}) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === "") continue;
    for (const item of Array.isArray(value) ? value : [value]) query.append(key, String(item));
  }
  const text = query.toString();
  return `/api/${path}${text ? `?${text}` : ""}`;
}

export type Loaded<T> = { data?: T; error?: string; loading: boolean };

export function useApi<T>(url: string | null): Loaded<T> {
  const [state, setState] = useState<Loaded<T> & { url: string | null }>({ url: null, loading: true });
  useEffect(() => {
    if (!url) return;
    const control = new AbortController();
    fetch(url, { signal: control.signal })
      .then(async (reply) => {
        if (reply.ok) return reply.json();
        const { detail } = await reply.json().catch(() => ({ detail: null }));
        throw new Error(typeof detail === "string" ? detail : `The server answered ${reply.status}`);
      })
      .then((data: T) => setState({ url, data, loading: false }))
      .catch((problem: Error) => {
        if (problem.name !== "AbortError") setState({ url, error: problem.message, loading: false });
      });
    return () => control.abort();
  }, [url]);
  return state.url === url ? state : { loading: true };
}
