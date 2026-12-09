"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { ArrowUpRight, BarChart3, BookOpen, ClipboardCheck, LogOut, ShieldCheck } from "lucide-react";
import type { CurrentUser } from "@/types";

export default function Header() {
  const [me, setMe] = useState<CurrentUser | null>(null);
  const pathname = usePathname();
  const current = (href: string) => (pathname === href ? "page" : undefined);

  useEffect(() => {
    fetch("/api/auth/me")
      .then((r) => (r.ok ? r.json() : null))
      .then(setMe)
      .catch(() => setMe(null));
  }, []);

  const logout = async () => {
    await fetch("/api/auth/logout", { method: "POST" });
    window.location.href = "/";
  };

  const remainingPct = me?.daily_token_limit
    ? Math.round((me.tokens_remaining / me.daily_token_limit) * 100)
    : null;

  return (
    <header className="site-header">
      <div className="header-inner">
        <Link href="/app" className="brand-lockup">
          <div className="brand-mark">
            <BarChart3 size={21} strokeWidth={2.5} aria-hidden="true" />
          </div>
          <div>
            <strong>ListingIQ</strong>
            <span>PRODUCT INTELLIGENCE</span>
          </div>
        </Link>

        <nav className="header-nav" aria-label="Main navigation">
          <Link href="/">Home</Link>
          <Link href="/app" aria-current={current("/app")}>Analyze</Link>
          <Link href="/app/scout" aria-current={current("/app/scout")}>Competitor Scout</Link>
        </nav>

        <div className="header-actions">
          {(me?.role === "admin" || me?.role === "reviewer") && (
            <Link href="/review" className="header-admin" aria-current={current("/review")} title="Review agents">
              <ClipboardCheck size={15} aria-hidden="true" /> <span>Review</span>
            </Link>
          )}
          {me?.role === "admin" && (
            <Link href="/admin" className="header-admin" aria-current={current("/admin")} title="Admin">
              <ShieldCheck size={15} aria-hidden="true" /> <span>Admin</span>
            </Link>
          )}
          {me?.role === "admin" && (
            <Link href="/admin/docs" className="header-admin" aria-current={current("/admin/docs")} title="Documentation">
              <BookOpen size={15} aria-hidden="true" /> <span>Docs</span>
            </Link>
          )}

          {me ? (
            <>
              <div className="user-chip" title={me.email}>
                <span className="user-avatar" aria-hidden="true">{me.email.charAt(0).toUpperCase()}</span>
                <span className="user-meta">
                  <span className="user-email">{me.email}</span>
                  {remainingPct !== null && (
                    <span className="budget-indicator"
                      title={`${me.tokens_remaining.toLocaleString()} of ${me.daily_token_limit.toLocaleString()} tokens left today`}
                    >
                      <span className="budget-dot" /> {remainingPct}% budget left
                    </span>
                  )}
                </span>
              </div>
              <button onClick={logout} className="header-signout" title="Sign out">
                <LogOut size={15} aria-hidden="true" /> <span>Sign out</span>
              </button>
            </>
          ) : (
            <Link href="/app#analyze" className="header-cta">Start analyzing <ArrowUpRight size={15} /></Link>
          )}
        </div>
      </div>
    </header>
  );
}
