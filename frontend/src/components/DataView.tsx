"use client";

import { useState } from "react";

/**
 * Readable rendering of an agent's input or output: objects as labelled
 * fields, lists as numbered items, nested parts collapsible. A raw JSON
 * toggle is kept for anything the readable view makes awkward.
 */
export default function DataView({ data }: { data: unknown }) {
  const [raw, setRaw] = useState(false);
  return (
    <div>
      <div className="flex justify-end mb-2">
        <button
          onClick={() => setRaw(!raw)}
          className="text-xs px-2 py-1 rounded border border-[var(--card-border)] hover:bg-[var(--background)]"
        >
          {raw ? "Readable view" : "Raw JSON"}
        </button>
      </div>
      {raw ? (
        <pre className="text-xs leading-relaxed overflow-x-auto p-3 rounded-lg bg-[var(--ink)] text-[#e6e9f2]">
          {JSON.stringify(data, null, 2)}
        </pre>
      ) : (
        <Value value={data} depth={0} />
      )}
    </div>
  );
}

const label = (key: string) => key.replace(/_/g, " ");

function Value({ value, depth }: { value: unknown; depth: number }) {
  if (value === null || value === undefined || value === "") {
    return <span className="text-[var(--text-muted)] italic">empty</span>;
  }
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="text-[var(--text-muted)] italic">none</span>;
    if (value.every((v) => typeof v !== "object" || v === null)) {
      return (
        <ul className="list-disc pl-5 space-y-0.5">
          {value.map((v, i) => <li key={i}>{String(v)}</li>)}
        </ul>
      );
    }
    return (
      <ol className="space-y-2">
        {value.map((v, i) => (
          <li key={i} className="pl-3 border-l-2 border-[var(--card-border)]">
            <div className="text-[10px] font-bold text-[var(--text-muted)] mb-1">#{i + 1}</div>
            <Value value={v} depth={depth + 1} />
          </li>
        ))}
      </ol>
    );
  }
  if (typeof value === "object") {
    return (
      <dl className="space-y-2">
        {Object.entries(value as Record<string, unknown>).map(([k, v]) => (
          <Field key={k} name={k} value={v} depth={depth} />
        ))}
      </dl>
    );
  }
  if (typeof value === "boolean") return <span>{value ? "yes" : "no"}</span>;
  return <span className="whitespace-pre-wrap break-words">{String(value)}</span>;
}

function Field({ name, value, depth }: { name: string; value: unknown; depth: number }) {
  const nested = typeof value === "object" && value !== null;
  const size = Array.isArray(value) ? value.length : nested ? Object.keys(value).length : 0;
  const [open, setOpen] = useState(depth < 1 || size <= 4);

  if (!nested) {
    return (
      <div className="grid grid-cols-[minmax(110px,30%)_1fr] gap-3 text-sm">
        <dt className="text-[var(--text-muted)] capitalize">{label(name)}</dt>
        <dd className="min-w-0"><Value value={value} depth={depth + 1} /></dd>
      </div>
    );
  }
  return (
    <div className="text-sm">
      <dt>
        <button onClick={() => setOpen(!open)} className="text-left font-semibold capitalize hover:text-[var(--accent)]">
          {open ? "▾" : "▸"} {label(name)}
          {Array.isArray(value) && <span className="ml-1 font-normal text-[var(--text-muted)]">({size})</span>}
        </button>
      </dt>
      {open && <dd className="mt-1.5 ml-3 pl-3 border-l border-[var(--card-border)]"><Value value={value} depth={depth + 1} /></dd>}
    </div>
  );
}
