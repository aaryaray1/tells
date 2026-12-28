import { useMemo } from "react";
import type { Cell, Finding, MapShape } from "./api";
import { findingKey } from "./format";

type Placed = Pin & { atX: number; atY: number };
type Pin = { key: string; x: number; y: number; aim: [number, number] | null; label: string };

type Props = {
  shape: MapShape;
  heat: Cell[];
  heatSize: number;
  heatLabel: string | null;
  findings?: Finding[];
  pins?: Pin[];
  selected?: string | null;
  onSelect?: (key: string) => void;
  sites?: Record<string, [number, number]>;
};

function boundsOf({ path, ...edge }: MapShape) {
  const numbers = (path.match(/-?\d+/g) ?? []).map(Number);
  if (numbers.length === 0) return { left: edge.left, top: edge.top, width: edge.right - edge.left, height: edge.bottom - edge.top };
  const xs = numbers.filter((_, i) => i % 2 === 0);
  const ys = numbers.filter((_, i) => i % 2 === 1);
  const left = Math.min(...xs);
  const top = Math.min(...ys);
  return { left, top, width: Math.max(...xs) - left, height: Math.max(...ys) - top };
}

type Box = ReturnType<typeof boundsOf>;

function apart(marks: Pin[], gap: number, box: Box) {
  const placed: Placed[] = [];
  for (const mark of marks) {
    const x0 = Math.min(Math.max(mark.x, box.left), box.left + box.width);
    const y0 = Math.min(Math.max(mark.y, box.top), box.top + box.height);
    const around = (from: number, step: number, low: number, high: number) => Array.from({ length: 200 }, (_, i) =>
      from + (i % 2 ? 1 : -1) * Math.ceil(i / 2) * step).filter((v) => v >= low && v <= high);
    const spots = around(y0, gap, box.top, box.top + box.height).flatMap((y) =>
      around(x0, gap / 4, box.left, box.left + box.width).map((x) => ({ x, y })));
    const spot = spots.find(({ x, y }) => !placed.some((p) => Math.hypot(p.atX - x, p.atY - y) < gap)) ?? { x: x0, y: y0 };
    placed.push({ ...mark, atX: spot.x, atY: spot.y });
  }
  return placed;
}

export function Board({ shape, heat, heatSize, heatLabel, findings = [], pins, selected, onSelect, sites = {} }: Props) {
  const box = useMemo(() => boundsOf(shape), [shape]);
  const unit = Math.max(box.width, box.height) / 100;
  const pad = unit * 3;
  const most = Math.max(1, ...heat.map((c) => c.rounds));
  const marks = apart(pins ?? findings.map((f, i) => ({
    key: findingKey(f), x: f.x, y: f.y, aim: f.aim, label: `Habit ${i + 1}: ${f.name}, ${f.abilityName}, ${f.hits} of ${f.rounds} rounds`,
  })), unit * 4, box);
  const ordered = marks.map((pin, i) => ({ pin, rank: i + 1, key: pin.key }));
  const front = ordered.sort((a, b) => Number(a.key === selected) - Number(b.key === selected) || b.rank - a.rank);

  return (
    <figure className="board">
      <svg
        viewBox={`${box.left - pad} ${box.top - pad} ${box.width + pad * 2} ${box.height + pad * 2}`}
        role="group"
        aria-label={`Map of ${shape.map}`}
      >
        <clipPath id="floor">
          <path d={shape.path} clipRule="evenodd" />
        </clipPath>
        <path d={shape.path} className="floor" fillRule="evenodd" strokeWidth={unit * 0.35} />
        <g clipPath="url(#floor)">
          {heat.map((c) => (
            <rect
              key={`${c.cx},${c.cy}`}
              className="heat"
              x={c.cx * heatSize}
              y={c.cy * heatSize}
              width={heatSize}
              height={heatSize}
              opacity={0.12 + 0.78 * Math.sqrt(c.rounds / most)}
            >
              <title>{`${c.rounds} rounds`}</title>
            </rect>
          ))}
        </g>
        {Object.entries(sites).map(([name, [x, y]]) => (
          <text key={name} x={x} y={y} className="site-name" strokeWidth={unit} fontSize={unit * 7}>{name}</text>
        ))}
        {front.map(({ pin: f, key }) => f.aim && (
          <line key={`aim-${key}`} x1={f.x} y1={f.y} x2={f.x + f.aim[0] * unit * 5} y2={f.y + f.aim[1] * unit * 5}
            className="pin-aim" strokeWidth={unit * 0.6} />
        ))}
        {front.map(({ pin: f, key }) => (f.atX !== f.x || f.atY !== f.y) && (
          <g key={`from-${key}`} className="pin-from" strokeWidth={unit * 0.35}>
            <line x1={f.x} y1={f.y} x2={f.atX} y2={f.atY} />
            <circle cx={f.x} cy={f.y} r={unit * 0.7} />
          </g>
        ))}
        {front.map(({ pin: f, rank, key }) => (
          <g
            key={key}
            className={key === selected ? "pin is-selected" : "pin"}
            transform={`translate(${f.atX} ${f.atY})`}
            {...(onSelect ? { role: "button", tabIndex: 0, "aria-pressed": key === selected } : { role: "img" })}
            aria-label={f.label}
            onClick={() => onSelect?.(key)}
            onKeyDown={(e) => {
              if (e.key !== "Enter" && e.key !== " ") return;
              e.preventDefault();
              onSelect?.(key);
            }}
          >
            <circle r={unit * 4} className="pin-target" />
            <circle r={unit * (key === selected ? 2.7 : 2.1)} className="pin-dot" strokeWidth={unit * 0.4} />
            <text textAnchor="middle" dominantBaseline="central" fontSize={unit * 2.4}>
              {rank}
            </text>
          </g>
        ))}
      </svg>
      {heatLabel && (
        <figcaption>
          <span className="heat-key" aria-hidden="true" />
          {heatLabel}, from 1 round (light) to {most} (dark)
        </figcaption>
      )}
    </figure>
  );
}
