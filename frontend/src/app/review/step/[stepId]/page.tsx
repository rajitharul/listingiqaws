"use client";

import { use, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import Header from "@/components/Header";
import DataView from "@/components/DataView";
import type { CurrentUser, ReviewStep, ReviewVerdict } from "@/types";

const VERDICTS: { value: ReviewVerdict; label: string; tone: string }[] = [
  { value: "good", label: "Good", tone: "var(--score-high)" },
  { value: "partly", label: "Partly right", tone: "var(--score-mid)" },
  { value: "bad", label: "Wrong", tone: "var(--score-low)" },
];

export default function ReviewStepPage({ params }: { params: Promise<{ stepId: string }> }) {
  const { stepId } = use(params);
  const [step, setStep] = useState<ReviewStep | null>(null);
  const [me, setMe] = useState<CurrentUser | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const res = await fetch(`/api/review/steps/${stepId}`);
    if (!res.ok) {
      setError(res.status === 403 ? "Reviewer access required."
        : (await res.json().catch(() => ({}))).detail ?? "Could not load this step.");
      return;
    }
    setStep(await res.json());
  }, [stepId]);

  useEffect(() => {
    load();
    fetch("/api/auth/me").then((r) => (r.ok ? r.json() : null)).then(setMe).catch(() => {});
  }, [load]);

  const toggleGolden = async () => {
    if (!step) return;
    const res = await fetch(`/api/admin/golden/${step.step_id}`, { method: step.golden ? "DELETE" : "PUT" });
    if (res.ok) load();
    else setError((await res.json().catch(() => ({}))).detail ?? "Could not update the golden set.");
  };

  return (
    <div className="min-h-screen flex flex-col">
      <Header />
      <main className="flex-1 max-w-6xl mx-auto w-full px-6 py-8 space-y-6">
        <Link href="/review" className="text-sm text-[var(--accent)] hover:underline">← Back to review</Link>

        {error && (
          <div role="alert" className="glass-card p-4 border-[var(--score-low)]/30 bg-[var(--score-low)]/5">
            <p className="text-sm text-[var(--score-low)]">{error}</p>
          </div>
        )}

        {!step ? (
          !error && <p className="text-sm text-[var(--text-muted)]">Loading…</p>
        ) : (
          <>
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <p className="text-xs font-bold tracking-wider text-[var(--accent)] uppercase">
                  Step {step.seq} · {step.unit === "scoring" ? "scoring (shared)" : step.unit}
                </p>
                <h1 className="text-2xl font-extrabold tracking-tight">{step.label}</h1>
                <p className="text-sm text-[var(--text-muted)] mt-1">
                  {step.run.product_title}
                  {step.run.subcategory && ` · ${step.run.subcategory}`}
                  {` · ${new Date(step.created_at).toLocaleString()} · ${Math.round(step.duration_ms)} ms · ${step.tokens.toLocaleString()} tokens`}
                </p>
              </div>
              {me?.role === "admin" && (
                <button onClick={toggleGolden}
                  className="text-sm px-3 py-2 rounded-lg border border-[var(--card-border)] hover:bg-[var(--card-bg)]">
                  {step.golden ? "★ Golden case: remove" : "☆ Add to golden set"}
                </button>
              )}
            </div>

            {step.high_risk && (
              <div className="glass-card p-4 border-[var(--gold-deep)]/30 bg-[var(--gold)]/10 text-sm">
                {step.unit === "scoring"
                  ? "Scoring agents share one set of rules, so feedback here affects how competitors, rewrites and the listing are all scored."
                  : "This step decides who the competitors are. Changes here always need an admin's approval."}
              </div>
            )}

            <div className="grid gap-6 lg:grid-cols-2 items-start">
              <section className="glass-card p-5 min-w-0">
                <h2 className="font-bold mb-3">What the agent was given</h2>
                <DataView data={step.input} />
              </section>
              <section className="glass-card p-5 min-w-0">
                <h2 className="font-bold mb-3">What the agent returned</h2>
                <DataView data={step.output} />
              </section>
            </div>

            <FeedbackForm stepId={step.step_id} onSaved={load} />

            {step.feedback.length > 0 && (
              <section className="glass-card p-5">
                <h2 className="font-bold mb-3">Feedback so far</h2>
                <ul className="space-y-3">
                  {step.feedback.map((f) => {
                    const v = VERDICTS.find((x) => x.value === f.verdict);
                    return (
                      <li key={f.feedback_id} className="text-sm border-l-4 pl-3" style={{ borderColor: v?.tone }}>
                        <div className="font-semibold">
                          {v?.label ?? f.verdict}
                          <span className="ml-2 font-normal text-xs text-[var(--text-muted)]">
                            {f.author} · {new Date(f.created_at).toLocaleString()} · {f.status}
                          </span>
                        </div>
                        {f.comment && <p className="mt-1 whitespace-pre-wrap">{f.comment}</p>}
                        {f.correction && (
                          <p className="mt-1 whitespace-pre-wrap text-[var(--text-muted)]">
                            <strong>Should have been:</strong> {f.correction}
                          </p>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </section>
            )}
          </>
        )}
      </main>
    </div>
  );
}

function FeedbackForm({ stepId, onSaved }: { stepId: string; onSaved: () => void }) {
  const [verdict, setVerdict] = useState<ReviewVerdict | null>(null);
  const [comment, setComment] = useState("");
  const [correction, setCorrection] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!verdict) return;
    setSaving(true);
    const res = await fetch(`/api/review/steps/${stepId}/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ verdict, comment, correction }),
    });
    setSaving(false);
    if (!res.ok) {
      setMessage({ ok: false, text: (await res.json().catch(() => ({}))).detail ?? "Could not save." });
      return;
    }
    setMessage({ ok: true, text: "Feedback saved." });
    setVerdict(null); setComment(""); setCorrection("");
    onSaved();
  };

  return (
    <form onSubmit={submit} className="glass-card p-5 space-y-4">
      <h2 className="font-bold">Your feedback</h2>
      <fieldset>
        <legend className="text-sm mb-2">Did the agent get it right?</legend>
        <div className="flex flex-wrap gap-2">
          {VERDICTS.map((v) => (
            <button type="button" key={v.value} onClick={() => setVerdict(v.value)} aria-pressed={verdict === v.value}
              className="text-sm px-4 py-2 rounded-lg border-2 font-semibold"
              style={verdict === v.value
                ? { borderColor: v.tone, background: v.tone, color: "white" }
                : { borderColor: "var(--card-border)" }}>
              {v.label}
            </button>
          ))}
        </div>
      </fieldset>
      <label className="block text-sm">
        Comment {verdict && verdict !== "good" && <span className="text-[var(--score-low)]">(required)</span>}
        <textarea value={comment} onChange={(e) => setComment(e.target.value)} rows={3}
          placeholder="What is right or wrong, and why"
          className="mt-1 w-full px-3 py-2 rounded-lg border border-[var(--card-border)] bg-[var(--background)] text-sm" />
      </label>
      <label className="block text-sm">
        What it should have produced <span className="text-[var(--text-muted)]">(optional)</span>
        <textarea value={correction} onChange={(e) => setCorrection(e.target.value)} rows={3}
          placeholder="The correct answer, or the part that should change"
          className="mt-1 w-full px-3 py-2 rounded-lg border border-[var(--card-border)] bg-[var(--background)] text-sm" />
      </label>
      <div className="flex items-center gap-3">
        <button disabled={!verdict || saving}
          className="text-sm px-4 py-2 rounded-lg bg-[var(--accent)] text-white disabled:opacity-40">
          {saving ? "Saving…" : "Submit feedback"}
        </button>
        {message && (
          <span className={`text-sm ${message.ok ? "text-[var(--score-high)]" : "text-[var(--score-low)]"}`}>{message.text}</span>
        )}
      </div>
    </form>
  );
}
