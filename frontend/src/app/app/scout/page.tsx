"use client";

import { useEffect, useState } from "react";
import { ExternalLink, Loader2, Radar, Search, Star } from "lucide-react";
import Header from "@/components/Header";
import ScoutCrew from "@/components/ScoutCrew";
import { findCompetitors } from "@/lib/api";
import { MARKETS, detectMarket, marketLabel, rememberMarket } from "@/lib/market";
import { platformLabel } from "@/types";
import type { ScoutFindRequest, ScoutFindResponse } from "@/types";

type Form = Omit<ScoutFindRequest, "bullets" | "limit"> & { bullets: string; limit: number };

const EMPTY: Form = {
  title: "", brand: "", bullets: "", description: "",
  category: "", subcategory: "", market: "us", limit: 10,
};

const PRESETS: { label: string; data: Form }[] = [
  {
    label: "Magnesium Glycinate",
    data: {
      ...EMPTY,
      title: "PureCalm Magnesium Glycinate 400mg - 120 Vegan Capsules for Sleep and Muscle Relaxation",
      brand: "PureCalm",
      bullets: "High absorption chelated magnesium\nSupports restful sleep\nGentle on the stomach",
      category: "Minerals",
      subcategory: "Magnesium Glycinate",
    },
  },
  {
    label: "Vitamin C Serum",
    data: {
      ...EMPTY,
      title: "GlowSkin Vitamin C Serum for Face 20% with Hyaluronic Acid 30ml",
      brand: "GlowSkin",
      bullets: "20% vitamin C for brightening\nHyaluronic acid for hydration\nFor all skin types",
      category: "Serums",
      subcategory: "Vitamin C Serum",
    },
  },
  {
    label: "Creatine",
    data: {
      ...EMPTY,
      title: "NutriForce Creatine Monohydrate Powder 5000mg - Micronized Unflavored 300g",
      brand: "NutriForce",
      bullets: "5g micronized creatine per serving\n60 servings\nThird-party tested",
      category: "Sports Nutrition",
      subcategory: "Creatine Monohydrate",
    },
  },
];

const REPORT_LABELS: [string, string][] = [
  ["duplicates", "duplicate results merged"],
  ["same_product", "same product on another site merged"],
  ["own_brand", "of your own brand removed"],
  ["articles", "review articles removed"],
  ["non_rivals", "judged not a rival"],
  ["shopping_only", "in the pool with no page link"],
  ["failed_search_calls", "search calls failed"],
];

export default function ScoutPage() {
  const [form, setForm] = useState<Form>(EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ScoutFindResponse | null>(null);
  // The answer, held back while the crew plays its finale.
  const [pending, setPending] = useState<ScoutFindResponse | null>(null);
  const [seconds, setSeconds] = useState<number | null>(null);

  // Detected after mount: the browser's location and storage are client-only.
  useEffect(() => setForm((f) => ({ ...f, market: detectMarket() })), []);

  const set = (k: keyof Form) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    setForm({ ...form, [k]: k === "limit" ? Number(e.target.value) : e.target.value });

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setResult(null);
    const t0 = performance.now();
    try {
      const res = await findCompetitors({
        ...form,
        bullets: form.bullets.split("\n").map((b) => b.trim()).filter(Boolean),
      });
      setSeconds((performance.now() - t0) / 1000);
      setPending(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Scout request failed.");
      setBusy(false);
    }
  };

  const reveal = () => {
    setResult(pending);
    setPending(null);
    setBusy(false);
  };

  const canSubmit = form.title.trim().length >= 3 && form.subcategory.trim().length >= 2 && !busy;

  return (
    <div className="min-h-screen flex flex-col">
      <Header />
      <main className="flex-1 max-w-7xl mx-auto w-full px-5 sm:px-8 py-8 sm:py-12">
        <div className="space-y-10">
          <section className="analyze-section">
            <div className="section-heading">
              <div><span className="section-kicker">AGENT TEST BENCH</span><h2>Competitor Scout</h2></div>
              <p>Runs only the scout service: shopper searches, then the search pool, then the AI rerank. No pages are read and nothing is cached.</p>
            </div>

            <div className="glass-card listing-form-card">
              <div className="form-intro">
                <span className="form-icon"><Radar size={17} /></span>
                <div><h3>Product to scout</h3><p>Title and subcategory are required. We search the whole web like a shopper in the market you pick, so there is no store to pick.</p></div>
              </div>

              <div className="flex gap-2 flex-wrap preset-row">
                <span className="preset-label">QUICK START</span>
                {PRESETS.map((p) => (
                  <button key={p.label} type="button" onClick={() => setForm({ ...p.data, market: form.market })}
                    className="border border-[var(--card-border)] preset-button">
                    {p.label}
                  </button>
                ))}
              </div>

              <form onSubmit={submit} className="listing-form">
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  <div className="md:col-span-2">
                    <label htmlFor="s-title">Product title *</label>
                    <input id="s-title" value={form.title} onChange={set("title")} placeholder="e.g. Magnesium Glycinate 400mg, 120 Capsules" />
                  </div>
                  <div>
                    <label htmlFor="s-brand">Brand (excluded from results)</label>
                    <input id="s-brand" value={form.brand} onChange={set("brand")} placeholder="e.g. PureCalm" />
                  </div>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
                  <div>
                    <label htmlFor="s-sub">Subcategory *</label>
                    <input id="s-sub" value={form.subcategory} onChange={set("subcategory")} placeholder="e.g. Magnesium Glycinate" />
                  </div>
                  <div>
                    <label htmlFor="s-cat">Category</label>
                    <input id="s-cat" value={form.category} onChange={set("category")} placeholder="e.g. Minerals" />
                  </div>
                  <div>
                    <label htmlFor="s-market">Market (where shoppers are)</label>
                    <select id="s-market" value={form.market}
                      onChange={(e) => { setForm({ ...form, market: e.target.value }); rememberMarket(e.target.value); }}>
                      {MARKETS.map((m) => <option key={m.code} value={m.code}>{m.label}</option>)}
                    </select>
                  </div>
                  <div>
                    <label htmlFor="s-limit">Competitors to return</label>
                    <input id="s-limit" type="number" min={1} max={20} value={form.limit} onChange={set("limit")} />
                  </div>
                </div>
                <div>
                  <label htmlFor="s-bullets">Bullet points (one per line)</label>
                  <textarea id="s-bullets" value={form.bullets} onChange={set("bullets")} rows={3} />
                </div>
                <button type="submit" disabled={!canSubmit}>
                  {busy ? <><Loader2 size={15} className="animate-spin" /> Searching and ranking… usually ~20s</> : <><Search size={15} /> Find competitors</>}
                </button>
              </form>
            </div>
          </section>

          {error && (
            <div role="alert" className="glass-card p-6 border-[var(--score-low)]/30 bg-[var(--score-low)]/5">
              <p className="text-sm text-[var(--score-low)]">{error}</p>
            </div>
          )}

          {busy && (
            <ScoutCrew
              subject={form.subcategory}
              market={marketLabel(form.market)}
              finished={pending && {
                picked: pending.competitors.length,
                pool: pending.pool_size,
                considered: pending.considered,
              }}
              onDone={reveal}
            />
          )}

          {result && <ScoutResult result={result} seconds={seconds} />}
        </div>
      </main>
    </div>
  );
}

function ScoutResult({ result, seconds }: { result: ScoutFindResponse; seconds: number | null }) {
  const tokens = result.usage.prompt_tokens + result.usage.completion_tokens;
  const stats: [string, string | number][] = [
    ["Shopper searches", result.queries.length],
    ["Raw search results", result.considered],
    ["Products in pool", result.pool_size],
    ["Competitors picked", result.competitors.length],
    ["Tokens used", tokens.toLocaleString()],
    ["Time", seconds !== null ? `${seconds.toFixed(1)}s` : "—"],
  ];

  return (
    <section className="space-y-6">
      <div className="scout-stats">
        {stats.map(([label, value]) => (
          <div key={label} className="glass-card scout-stat">
            <span>{label}</span>
            <strong>{value}</strong>
          </div>
        ))}
      </div>

      {(result.rerank === "fallback" || result.queries_source === "fallback") && (
        <div className="glass-card p-4 border-[var(--score-mid)]/40 bg-[var(--score-mid)]/5 text-sm">
          {result.queries_source === "fallback" && <p>The search-writing model was unavailable, so plain category searches were used.</p>}
          {result.rerank === "fallback" && <p>The reranker was unavailable, so these are in search order with no relevance scores.</p>}
        </div>
      )}

      <div className="glass-card p-6">
        <h3 className="scout-h3">Step 1 · Searches a shopper in {result.market_name} would type
          <span className="scout-tag">{result.queries_source === "llm" ? "written by AI" : "plain fallback"}</span>
        </h3>
        <div className="flex flex-wrap gap-2 mt-3">
          {result.queries.map((q) => <span key={q} className="scout-chip"><Search size={12} /> {q}</span>)}
        </div>
      </div>

      <div className="glass-card p-6">
        <h3 className="scout-h3">Steps 2–3 · From search results to a pool</h3>
        <p className="text-sm text-[var(--text-muted)] mt-1">
          {result.considered} results became {result.pool_size} distinct products.
        </p>
        <ul className="scout-report">
          {REPORT_LABELS.filter(([k]) => result.report[k]).map(([k, label]) => (
            <li key={k}><strong>{result.report[k]}</strong> {label}</li>
          ))}
        </ul>
      </div>

      <div className="glass-card p-6">
        <h3 className="scout-h3">Step 4 · The closest rivals
          <span className="scout-tag">{result.rerank === "llm" ? "ranked by AI" : "search order"}</span>
        </h3>
        <ol className="scout-list">
          {result.competitors.map((c) => (
            <li key={`${c.rank}-${c.title}`} className="scout-row">
              <span className="scout-rank">{c.rank}</span>
              <div className="scout-main">
                {c.url ? (
                  <a href={c.url} target="_blank" rel="noopener noreferrer" className="scout-title">
                    {c.title} <ExternalLink size={12} />
                  </a>
                ) : (
                  <span className="scout-title">{c.title} <em>no page link</em></span>
                )}
                <div className="scout-meta">
                  <span>{c.domain || c.merchant}</span>
                  <span className="scout-platform">{platformLabel(c.platform)}</span>
                  {c.price && <span>{c.price}</span>}
                  {c.rating !== null && (
                    <span><Star size={11} /> {c.rating}{c.review_count ? ` (${c.review_count.toLocaleString()})` : ""}</span>
                  )}
                  <span>seen in {Math.min(c.appearances, result.queries.length)} of {result.queries.length} searches</span>
                </div>
                {c.reason && <p className="scout-reason">{c.reason}</p>}
              </div>
              <div className="scout-relevance" title="Reranker relevance, 0-10">
                {c.relevance !== null ? (
                  <>
                    <strong>{c.relevance.toFixed(0)}</strong><span>/10</span>
                    <div className="scout-bar"><i style={{ width: `${c.relevance * 10}%` }} /></div>
                  </>
                ) : <span>—</span>}
              </div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
