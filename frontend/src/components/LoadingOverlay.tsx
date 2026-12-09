"use client";

import { useEffect, useRef, useState } from "react";
import { Check, PartyPopper } from "lucide-react";
import { Character, Confetti, Speech, type Act, type CrewState, type Look } from "@/components/ScoutCrew";

/**
 * The analysis crew: one character per pipeline stage, acting out that stage
 * while the run streams.
 *
 * Unlike the scout crew this is not timed. The backend emits a node_complete
 * event as each stage finishes, so a character starts work exactly when the
 * previous stage really ended. The finale plays once the result has arrived.
 */

const FINALE_MS = 1900;

// In graph order (backend/agents/orchestrator.py). Each line describes what
// that stage really does.
const STAGES: { nodeKey: string; name: string; role: string; act: Act; look: Look;
                lines: (topic: string) => string[]; done: string }[] = [
  { nodeKey: "input_parser", name: "Ivy", role: "The Reader", act: "inspect",
    look: { shirt: "#1e3a8a", hair: "#3b2a1f", skin: "#f2c9a0", long: true },
    lines: (t) => [`Reading about ${t}…`, "Spotting ingredients & claims…", "Any certifications?"],
    done: "Read your listing" },
  { nodeKey: "category_classifier", name: "Cal", role: "The Librarian", act: "sort",
    look: { shirt: "#e08a12", hair: "#1f1f24", skin: "#c68b5e", long: false },
    lines: () => ["Which aisle is this in?", "Picking the scoring rubric…", "Weighing each dimension…"],
    done: "Picked the rubric" },
  { nodeKey: "competitor_scout", name: "Sam", role: "The Scout", act: "type",
    look: { shirt: "#188b67", hair: "#7a3e1d", skin: "#e8b48a", long: false },
    lines: (t) => [`Searching "${t}" like a shopper…`, "Checking every store…", "Reading competitor pages…"],
    done: "Found the rivals" },
  { nodeKey: "competitor_analyzer", name: "Ana", role: "The Counter", act: "inspect",
    look: { shirt: "#7c3aed", hair: "#4a2c2a", skin: "#f5d3b3", long: true },
    lines: () => ["Counting keywords…", "Which claims repeat?", "Tallying trust signals…"],
    done: "Counted the patterns" },
  { nodeKey: "competitor_scorer", name: "Rita", role: "The Judge", act: "judge",
    look: { shirt: "#111114", hair: "#4a2c2a", skin: "#f2c9a0", long: true },
    lines: () => ["Scoring each rival…", "Same rubric for everyone.", "Unreadable page? Not scored."],
    done: "Measured the benchmark" },
  { nodeKey: "listing_analyzer", name: "Leo", role: "The Examiner", act: "inspect",
    look: { shirt: "#1e3a8a", hair: "#1f1f24", skin: "#a8714a", long: false },
    lines: () => ["Now your listing…", "Checking each dimension…", "Noting the evidence…"],
    done: "Examined your listing" },
  { nodeKey: "benchmark_scorer", name: "Ben", role: "The Scorekeeper", act: "judge",
    look: { shirt: "#e08a12", hair: "#3b2a1f", skin: "#f5d3b3", long: false },
    lines: () => ["You vs the average…", "Finding the gaps…", "Where do you rank?"],
    done: "Scored your listing" },
  { nodeKey: "recommendation_engine", name: "Remy", role: "The Strategist", act: "think",
    look: { shirt: "#188b67", hair: "#1f1f24", skin: "#e8b48a", long: false },
    lines: () => ["Biggest gap first…", "What do rivals say better?", "Writing copy you can paste…"],
    done: "Planned the fixes" },
  { nodeKey: "rewrite_generator", name: "Wren", role: "The Writer", act: "type",
    look: { shirt: "#7c3aed", hair: "#7a3e1d", skin: "#f2c9a0", long: true },
    lines: () => ["Keyword-first version…", "Benefit-led version…", "Trust-forward version…"],
    done: "Wrote 3 rewrites" },
  { nodeKey: "rewrite_verifier", name: "Vera", role: "The Checker", act: "judge",
    look: { shirt: "#1e3a8a", hair: "#4a2c2a", skin: "#c68b5e", long: true },
    lines: () => ["Re-scoring each rewrite…", "No self-graded scores.", "Measured, not guessed."],
    done: "Checked the scores" },
];

interface Props {
  isVisible: boolean;
  completedNodes?: string[];
  subject?: string;
  /** True once the result has arrived; plays the finale, then calls onDone. */
  finished?: boolean;
  onDone?: () => void;
}

export default function LoadingOverlay({ isVisible, completedNodes = [], subject = "", finished = false, onDone }: Props) {
  const [elapsed, setElapsed] = useState(0);
  const doneRef = useRef(onDone);
  doneRef.current = onDone;

  useEffect(() => {
    if (!isVisible) return;
    setElapsed(0);
    const t0 = performance.now();
    const id = window.setInterval(() => setElapsed((performance.now() - t0) / 1000), 500);
    return () => window.clearInterval(id);
  }, [isVisible]);

  // With reduced motion there is nothing to watch, so hand over straight away.
  useEffect(() => {
    if (!finished) return;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const id = window.setTimeout(() => doneRef.current?.(), still ? 0 : FINALE_MS);
    return () => window.clearTimeout(id);
  }, [finished]);

  if (!isVisible) return null;

  const active = finished ? STAGES.length : STAGES.findIndex((s) => !completedNodes.includes(s.nodeKey));
  const current = active === -1 ? STAGES.length : active;
  const doneCount = finished ? STAGES.length : completedNodes.filter((n) => STAGES.some((s) => s.nodeKey === n)).length;
  const topic = subject.trim().toLowerCase().split(/\s+/).slice(0, 3).join(" ") || "this product";
  const working = STAGES[current];

  return (
    <div className="pcrew-overlay">
      <section className={`glass-card crew pcrew${finished ? " crew-finale" : ""}`} aria-live="polite"
               aria-label={finished ? "Analysis finished" : "Analysis is running"}>
        {finished && <Confetti />}
        <div className="pcrew-head">
          <div>
            <strong>{finished ? <><PartyPopper size={18} /> Your report is ready</> : "The analysis crew is on it"}</strong>
            <small>
              {finished
                ? "All 10 stages finished"
                : working
                  ? `Stage ${current + 1} of ${STAGES.length} · ${working.name}, ${working.role.toLowerCase()}`
                  : "Wrapping up…"}
            </small>
          </div>
          <span>{finished ? `Took ${Math.floor(elapsed)}s` : `${Math.floor(elapsed)}s · usually about a minute`}</span>
        </div>
        <div className="pcrew-progress" aria-hidden="true">
          <i style={{ width: `${(doneCount / STAGES.length) * 100}%` }} />
        </div>

        <ol className="pcrew-track">
          {STAGES.map((s, i) => {
            const state: CrewState = i < current ? "done" : i === current ? "working" : "waiting";
            return (
              <li key={s.nodeKey}
                  className={`crew-member crew-member-${state}${i === STAGES.length - 1 ? " pcrew-last" : ""}`}>
                <div className="crew-bubble-slot">
                  {state === "working" && <Speech key={s.nodeKey} texts={s.lines(topic)} />}
                </div>
                <div className="crew-avatar">
                  <Character act={s.act} look={s.look} state={state} />
                  {state === "done" && <span className="crew-check"><Check size={12} strokeWidth={3} /></span>}
                </div>
                <strong>{s.name}</strong>
                <small>{s.role}</small>
                <p>{state === "done" ? s.done : state === "working" ? "Working…" : "Waiting"}</p>
              </li>
            );
          })}
        </ol>
      </section>
    </div>
  );
}
