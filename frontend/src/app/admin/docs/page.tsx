"use client";

import { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import Header from "@/components/Header";
import type { AdminDoc, AdminDocSummary } from "@/types";

// Content is served by the backend to admins only (GET /api/admin/docs), not
// bundled here, because anything in the frontend bundle is public.
export default function AdminDocsPage() {
  const [pages, setPages] = useState<AdminDocSummary[]>([]);
  const [doc, setDoc] = useState<AdminDoc | null>(null);
  const [error, setError] = useState<string | null>(null);

  const open = async (slug: string) => {
    setError(null);
    const res = await fetch(`/api/admin/docs/${slug}`);
    if (!res.ok) {
      setError((await res.json().catch(() => ({}))).detail ?? "Could not load the document.");
      return;
    }
    setDoc(await res.json());
    window.history.replaceState(null, "", `#${slug}`);
    window.scrollTo({ top: 0 });
  };

  useEffect(() => {
    (async () => {
      const res = await fetch("/api/admin/docs");
      if (res.status === 403) return setError("Administrator access required.");
      if (!res.ok) return setError("Your session has expired. Please sign in again.");
      const list: AdminDocSummary[] = await res.json();
      setPages(list);
      const fromHash = window.location.hash.slice(1);
      const first = list.find((p) => p.slug === fromHash) ?? list[0];
      if (first) open(first.slug);
    })();
  }, []);

  return (
    <div className="min-h-screen flex flex-col">
      <Header />
      <main className="flex-1 max-w-6xl mx-auto w-full px-6 py-8">
        <div className="mb-6">
          <h1 className="text-2xl font-extrabold tracking-tight">Documentation</h1>
          <p className="text-sm text-[var(--text-muted)] mt-1">
            Internal notes for administrators: how the system is built and why.
          </p>
        </div>

        {error && (
          <div role="alert" className="glass-card p-4 mb-6 border-[var(--score-low)]/30 bg-[var(--score-low)]/5">
            <p className="text-sm text-[var(--score-low)]">{error}</p>
          </div>
        )}

        <div className="grid gap-6 md:grid-cols-[240px_1fr] items-start">
          <nav aria-label="Documents" className="glass-card p-2 md:sticky md:top-24">
            {pages.map((p) => (
              <button
                key={p.slug}
                onClick={() => open(p.slug)}
                aria-current={doc?.slug === p.slug ? "page" : undefined}
                className={`w-full text-left rounded-lg px-3 py-2.5 transition-colors ${
                  doc?.slug === p.slug
                    ? "bg-[var(--blue-wash)] text-[var(--accent)]"
                    : "hover:bg-[var(--background)]"
                }`}
              >
                <span className="block text-sm font-semibold">{p.title}</span>
                <span className="block text-xs text-[var(--text-muted)] mt-0.5">{p.summary}</span>
              </button>
            ))}
          </nav>

          <article className="glass-card p-6 md:p-8 min-w-0">
            {doc ? (
              <div className="doc-prose">
                <ReactMarkdown remarkPlugins={[remarkGfm]}>{doc.markdown}</ReactMarkdown>
              </div>
            ) : (
              !error && <p className="text-sm text-[var(--text-muted)]">Loading…</p>
            )}
          </article>
        </div>
      </main>
    </div>
  );
}
