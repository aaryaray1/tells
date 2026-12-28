import type { BriefHabit, Finding, Sample } from "./api";

export const percent = (share: number) => `${Math.round(share * 100)}%`;

export const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

export const plural = (count: number, word: string, many = `${word}s`) => `${count} ${count === 1 ? word : many}`;

const show = (day: string) =>
  new Date(`${day}T12:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

export const since = (day?: string) => (day ? `from ${show(day)}` : "date unknown");

export const leagueNote = (leagues?: string[]) =>
  leagues?.length ? `All of them are ${leagues.join(" and ")} matches.` : "League coverage unavailable.";

export const narrowed = (f: Record<string, string | undefined>) => Boolean(f.player || f.agent || f.patch || f.composition);

export const sideName = (side: string) => (side === "attacker" ? "attack" : "defense");

export function castTime(seconds: number) {
  const whole = Math.round(Math.abs(seconds));
  if (whole === 0) return "as the barriers drop";
  return seconds < 0 ? `${whole}s before the barriers drop` : `${whole}s into the round`;
}

export function dates(sample: Sample) {
  return sample.first && sample.last ? `${show(sample.first)} to ${show(sample.last)}` : "";
}

export const findingKey = (f: Finding | BriefHabit) => [f.player, f.league, f.agent, f.side, f.ability, ...f.cell].join("|");
