"use client";

import { useEffect, useRef, useState } from "react";
import { Check, Files, Package, StickyNote, Trophy } from "lucide-react";

/**
 * The scout crew: four characters acting out the scout service's four steps
 * while a request is in flight.
 *
 * The service answers in one response, so this cannot know which step is
 * really running. Steps advance on a timer shaped like a typical ~18s run, and
 * the last one (Rita, the reranker) keeps working until the answer arrives, so
 * the crew never claims to be finished before the data is. The finale shows
 * the real numbers from that answer, then hands over to the results.
 */

type Who = "andrew" | "jane" | "max" | "rita";
export type CrewState = "waiting" | "working" | "done";
type State = CrewState;

/** What a character does at their desk. Shared with the analysis crew. */
export type Act = "think" | "type" | "sort" | "judge" | "inspect";
export interface Look { shirt: string; hair: string; skin: string; long: boolean }

// The CSS animations are keyed by these class names (crew-andrew, …), named
// after the scout character who first had the act.
const ACT_CLASS: Record<Act, string> = { think: "andrew", type: "jane", sort: "max", judge: "rita", inspect: "inspect" };
const ACT: Record<Who, Act> = { andrew: "think", jane: "type", max: "sort", rita: "judge" };

export interface CrewFinish {
  picked: number;
  pool: number;
  considered: number;
}

// When each character starts, in seconds, for a typical run.
const STARTS: Record<Who, number> = { andrew: 0, jane: 3, max: 9, rita: 11.5 };
const ORDER: Who[] = ["andrew", "jane", "max", "rita"];
const FINALE_MS = 1900;

const CREW: Record<Who, { name: string; role: string; done: string; shirt: string;
                          hair: string; skin: string; long: boolean }> = {
  andrew: { name: "Andrew", role: "The Brainstormer", done: "Wrote the searches",
            shirt: "#1e3a8a", hair: "#3b2a1f", skin: "#f2c9a0", long: false },
  jane:   { name: "Jane", role: "The Searcher", done: "Collected the results",
            shirt: "#188b67", hair: "#7a3e1d", skin: "#e8b48a", long: true },
  max:    { name: "Max", role: "The Sorter", done: "Built the pool",
            shirt: "#d99820", hair: "#1f1f24", skin: "#c68b5e", long: false },
  rita:   { name: "Rita", role: "The Judge", done: "Ranked the rivals",
            shirt: "#7c3aed", hair: "#4a2c2a", skin: "#f5d3b3", long: true },
};

// What each character says while working. Each line describes what the scout
// service really does at that step.
function lines(who: Who, topic: string, market: string): string[] {
  switch (who) {
    case "andrew": return [`What would I type to buy ${topic}?`, `"best ${topic}"…`,
                           "By benefit, by size, by store…"];
    case "jane":   return [`Googling from ${market}…`, "Google Shopping too…",
                           "Grabbing every product link…"];
    case "max":    return ["Same product, two sites? Merged.", "Review article? Out.",
                           "Your own brand? Out."];
    case "rita":   return ["Same type and form? Rival ✓", "Different form? Not a rival ✗",
                           "Closest first, popular breaks ties."];
  }
}

// What travels to the next character when one finishes.
const HANDOFF = [
  { icon: StickyNote, label: "the searches" },
  { icon: Files, label: "the results" },
  { icon: Package, label: "the pool" },
];

export function Speech({ texts }: { texts: string[] }) {
  const [i, setI] = useState(0);
  const [n, setN] = useState(0);
  const text = texts[i % texts.length];

  useEffect(() => {
    if (n < text.length) {
      const id = window.setTimeout(() => setN(n + 1), 32);
      return () => window.clearTimeout(id);
    }
    const id = window.setTimeout(() => { setI(i + 1); setN(0); }, 1500);
    return () => window.clearTimeout(id);
  }, [n, i, text]);

  return (
    <div className="crew-speech" aria-hidden="true">
      {text.slice(0, n)}<span className="crew-caret" />
    </div>
  );
}

export function Character({ act, look: c, state, trophy = false }: { act: Act; look: Look; state: State; trophy?: boolean }) {
  return (
    <svg viewBox="0 0 120 112" className={`crew-figure crew-${ACT_CLASS[act]} crew-${state}`} aria-hidden="true">
      {/* Andrew's idea bulb, above everything else */}
      {act === "think" && (
        <g className="crew-bulb">
          <circle cx="84" cy="14" r="8" fill="#f8d24a" />
          <rect x="81" y="21" width="6" height="4" rx="1" fill="#9aa3b5" />
          <g className="crew-rays" stroke="#f1bd42" strokeWidth="2" strokeLinecap="round">
            <path d="M84 1 V-3" /><path d="M95 6 L98 3" /><path d="M73 6 L70 3" /><path d="M98 15 H102" />
          </g>
        </g>
      )}

      <g className="crew-body">
        <path d="M28 84 C28 62 38 54 50 54 C62 54 72 62 72 84 Z" fill={c.shirt} />
        <rect x="45" y="44" width="10" height="12" rx="4" fill={c.skin} />
        <g className="crew-head">
          {/* long hair: two side strands falling to the shoulders, nothing under the chin */}
          {c.long && (
            <g fill={c.hair}>
              <path d="M33 28 C29 40 30 54 34 60 L41 60 C38 50 37 40 39 28 Z" />
              <path d="M67 28 C71 40 70 54 66 60 L59 60 C62 50 63 40 61 28 Z" />
            </g>
          )}
          <circle cx="50" cy="32" r="17" fill={c.skin} />
          <path d="M33 30 C32 16 42 12 51 12 C61 12 68 18 67 30 C62 23 54 21 46 22 C40 23 36 26 33 30 Z" fill={c.hair} />
          <g className="crew-eyes">
            <circle cx="44" cy="33" r="2.1" fill="#1d2233" />
            <circle cx="56" cy="33" r="2.1" fill="#1d2233" />
          </g>
          <path d={state === "done" ? "M44 40 Q50 46 56 40" : "M45 41 Q50 43 55 41"}
                stroke="#1d2233" strokeWidth="1.8" fill="none" strokeLinecap="round" />
        </g>
      </g>

      {/* desk */}
      <rect x="6" y="80" width="108" height="32" rx="5" fill="#e9edf5" />
      <rect x="6" y="78" width="108" height="5" rx="2.5" fill="#d3dae8" />

      {/* props on the desk */}
      {act === "type" && (
        <g className="crew-laptop">
          <rect x="34" y="60" width="32" height="20" rx="3" fill="#2b3245" />
          <circle cx="50" cy="70" r="3" className="crew-screen" fill="#94a6d6" />
          <rect x="28" y="78" width="44" height="4" rx="2" fill="#4a5470" />
        </g>
      )}
      {act === "sort" && (
        <>
          <g fill="#fff8e8" stroke="#e8c98a">
            <rect x="12" y="70" width="18" height="9" rx="2" />
            <rect x="14" y="66" width="18" height="9" rx="2" />
          </g>
          <rect className="crew-flycard" x="14" y="62" width="18" height="9" rx="2" fill="#fff8e8" stroke="#e8c98a" />
          <path d="M80 66 L106 66 L102 80 L84 80 Z" fill="#b97a2a" />
          <rect x="78" y="62" width="30" height="5" rx="1.5" fill="#8c5a1a" />
        </>
      )}
      {act === "inspect" && (
        <g className="crew-paper">
          <rect x="78" y="66" width="30" height="14" rx="2" fill="#fff" stroke="#d3dae8" />
          <path d="M82 70 H104 M82 73.5 H100 M82 77 H102" stroke="#b8c3db" strokeWidth="1.4" strokeLinecap="round" />
        </g>
      )}
      {act === "judge" && (
        <>
          <rect x="82" y="72" width="22" height="7" rx="2" fill="#6b4a2b" />
          <g className="crew-impact" stroke="#e4ae34" strokeWidth="2" strokeLinecap="round">
            <path d="M80 66 L76 62" /><path d="M93 63 V58" /><path d="M106 66 L110 62" />
          </g>
        </>
      )}

      {/* arms, drawn over the desk so hands can rest on it */}
      <g transform="translate(34 62)">
        <g className="crew-arm crew-arm-l">
          <rect x="-4.5" y="0" width="9" height="24" rx="4.5" fill={c.shirt} />
          <circle cx="0" cy="26" r="5" fill={c.skin} />
        </g>
      </g>
      <g transform="translate(66 62)">
        <g className="crew-arm crew-arm-r">
          <rect x="-4.5" y="0" width="9" height="24" rx="4.5" fill={c.shirt} />
          <circle cx="0" cy="26" r="5" fill={c.skin} />
          {act === "inspect" && (
            <g className="crew-lens">
              <rect x="-1.5" y="27" width="3" height="9" rx="1.5" fill="#5b6378" />
              <circle cx="0" cy="41" r="6.5" fill="rgba(159, 181, 255, 0.45)" stroke="#2b3245" strokeWidth="2.2" />
            </g>
          )}
          {act === "judge" && !trophy && (
            <g>
              <rect x="-2" y="26" width="4" height="16" rx="1.5" fill="#8b6a48" />
              <rect x="-9" y="38" width="18" height="8" rx="2.5" fill="#6b4a2b" />
            </g>
          )}
        </g>
      </g>
    </svg>
  );
}

export function Confetti() {
  const colors = ["#1e3a8a", "#188b67", "#d99820", "#7c3aed", "#f1bd42", "#e35d6a"];
  return (
    <div className="crew-confetti" aria-hidden="true">
      {Array.from({ length: 36 }, (_, i) => (
        <i key={i} style={{
          left: `${(i * 37) % 100}%`,
          background: colors[i % colors.length],
          animationDelay: `${(i % 9) * 0.06}s`,
          animationDuration: `${1.2 + (i % 5) * 0.15}s`,
          ["--drift" as string]: `${((i * 53) % 60) - 30}px`,
        }} />
      ))}
    </div>
  );
}

export default function ScoutCrew({ subject, market, finished, onDone }: {
  subject: string;
  market: string;
  finished: CrewFinish | null;
  onDone: () => void;
}) {
  const [elapsed, setElapsed] = useState(0);
  const doneRef = useRef(onDone);
  doneRef.current = onDone;

  useEffect(() => {
    const t0 = performance.now();
    const id = window.setInterval(() => setElapsed((performance.now() - t0) / 1000), 200);
    return () => window.clearInterval(id);
  }, []);

  // The finale plays once the real answer is in, then hands over. With
  // reduced motion there is nothing to watch, so hand over straight away.
  // Keyed on arrival, not on the object, which the parent rebuilds each render.
  const arrived = finished !== null;
  useEffect(() => {
    if (!arrived) return;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const id = window.setTimeout(() => doneRef.current(), still ? 0 : FINALE_MS);
    return () => window.clearTimeout(id);
  }, [arrived]);

  const timed = [...ORDER].reverse().find((w) => elapsed >= STARTS[w]) ?? "andrew";
  const activeIndex = finished ? ORDER.length : ORDER.indexOf(timed);
  const topic = subject.trim().toLowerCase() || "this product";
  const handoff = activeIndex > 0 && activeIndex < ORDER.length ? HANDOFF[activeIndex - 1] : null;

  return (
    <section className={`glass-card crew${finished ? " crew-finale" : ""}`} aria-live="polite"
             aria-label={finished ? "Competitor Scout finished" : "Competitor Scout is working"}>
      {finished && <Confetti />}
      <div className="crew-head">
        <strong>
          {finished
            ? `Done! ${finished.picked} rivals picked from ${finished.pool} products`
            : "The scout crew is on it"}
        </strong>
        <span>
          {finished ? `${finished.considered} search results checked`
                    : `${Math.floor(elapsed)}s · usually about 20s`}
        </span>
      </div>

      <ol className="crew-track">
        {handoff && (
          <li key={activeIndex} className="crew-handoff" aria-hidden="true"
              style={{ ["--from" as string]: `${((activeIndex - 0.5) / 4) * 100}%`,
                       ["--to" as string]: `${((activeIndex + 0.5) / 4) * 100}%` }}>
            <span><handoff.icon size={15} /> {handoff.label}</span>
          </li>
        )}
        {ORDER.map((who, i) => {
          const state: State = i < activeIndex ? "done" : i === activeIndex ? "working" : "waiting";
          const c = CREW[who];
          const trophy = !!finished && who === "rita";
          return (
            <li key={who} className={`crew-member crew-member-${state}`}>
              <div className="crew-bubble-slot">
                {state === "working" && <Speech key={who} texts={lines(who, topic, market)} />}
                {trophy && (
                  <div className="crew-speech crew-speech-win">
                    <Trophy size={13} /> Top {finished.picked} found!
                  </div>
                )}
              </div>
              <div className="crew-avatar">
                <Character act={ACT[who]} look={c} state={state} trophy={trophy} />
                {state === "done" && <span className="crew-check"><Check size={12} strokeWidth={3} /></span>}
              </div>
              <strong>{c.name}</strong>
              <small>{c.role}</small>
              <p>{state === "done" ? c.done : state === "working" ? "Working…" : "Waiting for a hand-off"}</p>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
