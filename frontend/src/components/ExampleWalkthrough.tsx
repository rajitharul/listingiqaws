"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, BadgeCheck, ClipboardList, Lightbulb, Pause, PenLine, Play, RotateCcw, Search, Star, Target } from "lucide-react";

// Every figure below is copied from one real pipeline run (Amazon data,
// fetched 12 Sep 2026) — the landing page quotes no number the product
// did not actually produce.

const LISTING = {
  brand: "NutriForce",
  title: "Creatine Monohydrate Powder 5000mg Micronized Unflavored 300g",
  bullets: ["5g per serving", "60 servings", "Unflavoured"],
  description: "Pure creatine powder.",
};

const COMPETITORS = [
  { brand: "Optimum Nutrition", price: "$15.97", rating: 4.6, reviews: "78,889" },
  { brand: "Nutricost", price: "$21.50", rating: 4.7, reviews: "60,157" },
  { brand: "BulkSupplements", price: "$27.97", rating: 4.6, reviews: "31,301" },
  { brand: "THORNE", price: "$44.00", rating: 4.7, reviews: "18,100" },
  { brand: "Force Factor", price: "$19.99", rating: 4.6, reviews: "4,930" },
  { brand: "HEARTHY FOODS", price: "$10.99", rating: 4.7, reviews: "3,252" },
];

const DIMENSIONS = [
  { name: "Benefit positioning", you: 0, them: 7.7 },
  { name: "Trust signals", you: 0, them: 7.4 },
  { name: "Allergen & dietary", you: 0, them: 5.3 },
  { name: "Third-party testing", you: 0, them: 4.3 },
  { name: "Mixability & taste", you: 3, them: 5.8 },
  { name: "Format & convenience", you: 3, them: 5.0 },
  { name: "Keyword coverage", you: 7, them: 7.9 },
  { name: "Micronization & purity", you: 7, them: 7.0 },
  { name: "Serving size & dosage", you: 7, them: 7.0 },
];

const FIXES = [
  {
    dimension: "Benefit positioning",
    lift: "0 → 7.5",
    evidence: "5 of 10 competitors lead with muscle strength and building benefits.",
    copy: "Supports Muscle Strength & Muscle Building: enhance your workouts with pure creatine, designed to boost strength and endurance.",
  },
  {
    dimension: "Trust signals",
    lift: "0 → 7.0",
    evidence: "6 of 10 competitors emphasise quality testing.",
    copy: "Quality Tested: rigorously tested for purity and potency.",
  },
  {
    dimension: "Mixability & taste",
    lift: "3 → 5.5",
    evidence: "8 of 10 competitors highlight how easily it mixes.",
    copy: "Easy Mixability: micronized creatine dissolves quickly in water, with no gritty residue.",
  },
];

const REWRITE = {
  title: "NutriForce Certified Pure Creatine Monohydrate Powder, 300g",
  bullets: [
    "THIRD-PARTY TESTED: Verified for purity and safety.",
    "QUALITY ASSURED: Rigorously tested for consistent potency.",
    "SUPPORTS MUSCLE GROWTH: Elevate your fitness routine.",
    "MICRONIZED & UNFLAVORED: Easy to mix with no aftertaste.",
  ],
};

// `ms` is how long each step stays on screen while playing; the busier steps
// get longer so they can actually be read.
const STEPS = [
  { icon: ClipboardList, label: "The listing", title: "A seller pastes their product page", ms: 6000 },
  { icon: Search, label: "Competitors", title: "ListingIQ finds the 10 real rivals", ms: 7000 },
  { icon: Target, label: "Scores", title: "Both are scored on the same rubric", ms: 9000 },
  { icon: Lightbulb, label: "Fixes", title: "The biggest gaps become a to-do list", ms: 9000 },
  { icon: PenLine, label: "Rewrite", title: "Rewrites are re-scored, not guessed", ms: 10000 },
];

export default function ExampleWalkthrough() {
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [inView, setInView] = useState(false);
  const [hovered, setHovered] = useState(false);
  const root = useRef<HTMLDivElement>(null);

  // Start paused for visitors who asked for less motion.
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) setPlaying(false);
  }, []);

  // Only run while the walkthrough is on screen, so nobody scrolls down to
  // find it already halfway through.
  useEffect(() => {
    const el = root.current;
    if (!el) return;
    const io = new IntersectionObserver(([e]) => setInView(e.isIntersecting), { threshold: 0.35 });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  // The progress bar's CSS animation is the timer: it pauses with the bar,
  // and its end advances the step.
  const running = playing && inView && !hovered;
  const last = STEPS.length - 1;
  const go = (i: number) => setStep((i + STEPS.length) % STEPS.length);

  return (
    <div className="ex" ref={root}>
      <ol className="ex-steps" role="tablist" aria-label="Example analysis steps">
        {STEPS.map(({ icon: Icon, label, title }, i) => (
          <li key={label}>
            <button
              type="button"
              role="tab"
              aria-selected={step === i}
              className={step === i ? "ex-step ex-step-active" : i < step ? "ex-step ex-step-done" : "ex-step"}
              onClick={() => setStep(i)}
            >
              <span className="ex-step-icon"><Icon size={16} aria-hidden="true" /></span>
              <span><small>Step {i + 1} · {label}</small>{title}</span>
              {step === i && (
                <span className="ex-progress" aria-hidden="true">
                  <i
                    key={step}
                    style={{ animationDuration: `${STEPS[i].ms}ms`, animationPlayState: running ? "running" : "paused" }}
                    onAnimationEnd={() => go(step + 1)}
                  />
                </span>
              )}
            </button>
          </li>
        ))}
      </ol>

      <div
        className="ex-panel"
        role="tabpanel"
        aria-live={playing ? "off" : "polite"}
        onMouseEnter={() => setHovered(true)}
        onMouseLeave={() => setHovered(false)}
      >
        {step === 0 && (
          <div className="ex-body" key={0}>
            <p className="ex-lead">
              Meet <b>{LISTING.brand}</b>, a creatine powder on Amazon. Here is everything its product page says:
            </p>
            <div className="ex-product">
              <div className="ex-jar" aria-hidden="true"><span>CREATINE</span></div>
              <div>
                <small>{LISTING.brand}</small>
                <h4>{LISTING.title}</h4>
                <ul>{LISTING.bullets.map((b) => <li key={b}>{b}</li>)}</ul>
                <p>{LISTING.description}</p>
              </div>
            </div>
            <p className="ex-question">It isn&apos;t wrong, it just doesn&apos;t say much. But how far behind is it, and in what?</p>
          </div>
        )}

        {step === 1 && (
          <div className="ex-body" key={1}>
            <p className="ex-lead">
              ListingIQ searches Amazon for <b>&ldquo;Creatine Monohydrate&rdquo;</b> and pulls the top 10 listings a shopper
              would compare it with, with live prices, ratings and review counts.
            </p>
            <ul className="ex-comp-list">
              {COMPETITORS.map((c) => (
                <li key={c.brand}>
                  <strong>{c.brand}</strong>
                  <span><Star size={12} aria-hidden="true" /> {c.rating}</span>
                  <span>{c.reviews} reviews</span>
                  <b>{c.price}</b>
                </li>
              ))}
            </ul>
            <p className="ex-note">+4 more listings · Live Amazon data, fetched 12 Sep 2026</p>
          </div>
        )}

        {step === 2 && (
          <div className="ex-body" key={2}>
            <div className="ex-score-row">
              <div className="ex-score"><span>Overall score</span><strong>3.1<small>/10</small></strong></div>
              <p className="ex-lead">
                Every competitor is graded on the same 9-point creatine rubric. NutriForce scores <b>3.1</b> and beats
                none of the 10, and the gaps show exactly why.
              </p>
            </div>
            <div className="ex-legend"><i className="ex-you" /> NutriForce <i className="ex-them" /> Competitor average</div>
            <ul className="ex-bars">
              {DIMENSIONS.map((d) => (
                <li key={d.name}>
                  <span>{d.name}</span>
                  <div>
                    <i className="ex-you" style={{ width: `${d.you * 10}%` }} />
                    <i className="ex-them" style={{ width: `${d.them * 10}%` }} />
                  </div>
                  <em className={d.them - d.you > 1 ? "ex-gap" : "ex-even"}>
                    {d.them - d.you > 0.05 ? `−${(d.them - d.you).toFixed(1)}` : "even"}
                  </em>
                </li>
              ))}
            </ul>
          </div>
        )}

        {step === 3 && (
          <div className="ex-body" key={3}>
            <p className="ex-lead">
              The weakest, most heavily weighted gaps come first. Each fix shows the competitor evidence behind it and
              copy you can paste.
            </p>
            <ol className="ex-fixes">
              {FIXES.map((f, i) => (
                <li key={f.dimension}>
                  <div className="ex-fix-top"><span>0{i + 1}</span><strong>{f.dimension}</strong><em>{f.lift}</em></div>
                  <p>{f.evidence}</p>
                  <blockquote>{f.copy}</blockquote>
                </li>
              ))}
            </ol>
          </div>
        )}

        {step === 4 && (
          <div className="ex-body" key={4}>
            <div className="ex-compare">
              <div className="ex-card-before">
                <small>Before</small>
                <h4>{LISTING.title}</h4>
                <ul>{LISTING.bullets.map((b) => <li key={b}>{b}</li>)}</ul>
                <strong>3.1</strong>
              </div>
              <ArrowRight className="ex-arrow" size={22} aria-hidden="true" />
              <div className="ex-card-after">
                <small>Best rewrite</small>
                <h4>{REWRITE.title}</h4>
                <ul>{REWRITE.bullets.map((b) => <li key={b}>{b}</li>)}</ul>
                <strong>5.0 <em><BadgeCheck size={13} aria-hidden="true" /> Measured</em></strong>
              </div>
            </div>
            <p className="ex-note ex-honest">
              The AI that wrote this rewrite predicted it would score <b>9.2</b>. ListingIQ re-scored it against the same
              competitors and it measured <b>5.0</b>, so <b>5.0</b> is the number you see. Claims like &ldquo;third-party
              tested&rdquo; are suggestions: only publish what is true for your product.
            </p>
          </div>
        )}

        <div className="ex-nav">
          <button type="button" onClick={() => go(step - 1)} disabled={step === 0} aria-label="Previous step">
            <ArrowLeft size={14} aria-hidden="true" /> Back
          </button>
          <div className="ex-nav-mid">
            <button
              type="button"
              className="ex-play"
              onClick={() => setPlaying((p) => !p)}
              aria-label={playing ? "Pause walkthrough" : "Play walkthrough"}
            >
              {playing ? <Pause size={14} aria-hidden="true" /> : <Play size={14} aria-hidden="true" />}
            </button>
            <span>
              {step + 1} / {STEPS.length}
              <small>{!playing ? "Paused" : hovered ? "Paused while you read" : "Playing"}</small>
            </span>
          </div>
          <button type="button" className="ex-next" onClick={() => go(step + 1)}>
            {step === last ? <>Start over <RotateCcw size={14} aria-hidden="true" /></> : <>Next step <ArrowRight size={14} aria-hidden="true" /></>}
          </button>
        </div>
      </div>
    </div>
  );
}
