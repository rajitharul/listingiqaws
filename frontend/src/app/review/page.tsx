"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import Header from "@/components/Header";
import type { ReviewQueueItem, ReviewRun, ReviewRunDetail } from "@/types";

type Tab = "queue" | "runs";

const when = (iso: string) => new Date(iso).toLocaleString();

export default function ReviewPage() {
  const [tab, setTab] = useState<Tab>("queue");
  const [error, setError] = useState<string | null>(null);

  return (
    <div className="min-h-screen flex flex-col">
      <Header />
      <main className="flex-1 max-w-6xl mx-auto w-full px-6 py-8 space-y-6">
        <div>
          <h1 className="text-2xl font-extrabold tracking-tight">Agent review</h1>
          <p className="text-sm text-[var(--text-muted)] mt-1">
            See what each agent was given and what it produced, and say whether it got it right.
          </p>
        </div>

        <div className="flex gap-2" role="tablist">
          {(["queue", "runs"] as Tab[]).map((t) => (
            <button
              key={t}
              role="tab"
              aria-selected={tab === t}
              onClick={() => setTab(t)}
              className={`text-sm px-4 py-2 rounded-lg font-semibold ${
                tab === t ? "bg-[var(--accent)] text-white" : "border border-[var(--card-border)] hover:bg-[var(--card-bg)]"
              }`}
            >
              {t === "queue" ? "Review queue" : "All runs"}
            </button>
          ))}
        </div>

        {error && (
          <div role="alert" className="glass-card p-4 border-[var(--score-low)]/30 bg-[var(--score-low)]/5">
            <p className="text-sm text-[var(--score-low)]">{error}</p>
          </div>
        )}

        {tab === "queue" ? <Queue onError={setError} /> : <Runs onError={setError} />}
      </main>
    </div>
  );
}

async function getJson<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (res.status === 403) throw new Error("Reviewer access required.");
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? "Could not load.");
  return res.json();
}

function Queue({ onError }: { onError: (e: string | null) => void }) {
  const [items, setItems] = useState<ReviewQueueItem[] | null>(null);

  useEffect(() => {
    getJson<ReviewQueueItem[]>("/api/review/queue?limit=30")
      .then((d) => { setItems(d); onError(null); })
      .catch((e) => onError(e.message));
  }, [onError]);

  if (!items) return <p className="text-sm text-[var(--text-muted)]">Loading…</p>;
  if (items.length === 0) {
    return <p className="text-sm text-[var(--text-muted)]">Nothing waiting. Every captured step has feedback.</p>;
  }
  return (
    <section className="glass-card divide-y divide-[var(--card-border)]">
      {items.map((i) => (
        <Link key={i.step_id} href={`/review/step/${i.step_id}`}
          className="flex items-center justify-between gap-4 px-5 py-3.5 hover:bg-[var(--background)]">
          <div className="min-w-0">
            <div className="text-sm font-semibold">{i.label}</div>
            <div className="text-xs text-[var(--text-muted)] truncate">
              {i.product_title} {i.subcategory && `· ${i.subcategory}`}
            </div>
          </div>
          <span className="text-xs text-[var(--text-muted)] whitespace-nowrap">{when(i.created_at)}</span>
        </Link>
      ))}
    </section>
  );
}

function Runs({ onError }: { onError: (e: string | null) => void }) {
  const [q, setQ] = useState("");
  const [runs, setRuns] = useState<ReviewRun[] | null>(null);
  const [open, setOpen] = useState<ReviewRunDetail | null>(null);

  const search = useCallback(async (text: string) => {
    try {
      setRuns(await getJson<ReviewRun[]>(`/api/review/runs?q=${encodeURIComponent(text)}`));
      onError(null);
    } catch (e) {
      onError(e instanceof Error ? e.message : "Could not load runs.");
    }
  }, [onError]);

  useEffect(() => { search(""); }, [search]);

  const toggle = async (runId: string) => {
    if (open?.run_id === runId) return setOpen(null);
    try {
      setOpen(await getJson<ReviewRunDetail>(`/api/review/runs/${runId}`));
    } catch (e) {
      onError(e instanceof Error ? e.message : "Could not load the run.");
    }
  };

  return (
    <div className="space-y-4">
      <form onSubmit={(e) => { e.preventDefault(); search(q); }} className="flex gap-2">
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search by product, brand or subcategory"
          aria-label="Search runs"
          className="flex-1 px-3 py-2 rounded-lg border border-[var(--card-border)] bg-[var(--card-bg)] text-sm"
        />
        <button className="text-sm px-4 py-2 rounded-lg bg-[var(--accent)] text-white">Search</button>
      </form>

      {!runs ? (
        <p className="text-sm text-[var(--text-muted)]">Loading…</p>
      ) : runs.length === 0 ? (
        <p className="text-sm text-[var(--text-muted)]">No runs found.</p>
      ) : (
        <section className="glass-card divide-y divide-[var(--card-border)]">
          {runs.map((r) => (
            <div key={r.run_id}>
              <button onClick={() => toggle(r.run_id)} aria-expanded={open?.run_id === r.run_id}
                className="w-full flex items-center justify-between gap-4 px-5 py-3.5 text-left hover:bg-[var(--background)]">
                <div className="min-w-0">
                  <div className="text-sm font-semibold truncate">{r.product_title}</div>
                  <div className="text-xs text-[var(--text-muted)]">
                    {[r.brand_name, r.subcategory, r.platform, r.market].filter(Boolean).join(" · ")}
                  </div>
                </div>
                <div className="text-xs text-[var(--text-muted)] text-right whitespace-nowrap">
                  <div>{when(r.created_at)}</div>
                  <div>{r.feedback_count ?? 0} feedback</div>
                </div>
              </button>
              {open?.run_id === r.run_id && (
                <ol className="px-5 pb-4 grid gap-1.5 sm:grid-cols-2">
                  {open.steps.map((s) => (
                    <li key={s.step_id}>
                      <Link href={`/review/step/${s.step_id}`}
                        className="flex justify-between gap-3 px-3 py-2 rounded-lg border border-[var(--card-border)] hover:bg-[var(--background)] text-sm">
                        <span>{s.seq}. {s.label}{s.golden && <span className="ml-2 text-xs text-[var(--gold-deep)]">★ golden</span>}</span>
                        <span className="text-xs text-[var(--text-muted)]">
                          {s.feedback_count > 0 ? `${s.feedback_count} feedback` : "not reviewed"}
                        </span>
                      </Link>
                    </li>
                  ))}
                </ol>
              )}
            </div>
          ))}
        </section>
      )}
    </div>
  );
}
