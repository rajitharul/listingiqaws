import Link from "next/link";
import { cookies } from "next/headers";
import {
  ArrowRight,
  BarChart3,
  ClipboardList,
  PenLine,
  Search,
} from "lucide-react";
import ExampleWalkthrough from "@/components/ExampleWalkthrough";

const SESSION_COOKIE = "liq_session";

const STEPS = [
  {
    icon: ClipboardList,
    title: "Paste your product page.",
    body: "Add the title, bullet points and description.",
  },
  {
    icon: Search,
    title: "See what competitors do better.",
    body: "We compare your page with your top 10 competitors.",
  },
  {
    icon: PenLine,
    title: "Get better content.",
    body: "Get rewrites that speak to what your customers care about.",
  },
];

// Facts about the pipeline itself, not customer metrics: the landing page
// must not quote a number the product cannot back up.
const FACTS = [
  { value: "10", label: "Real competitors", detail: "found and scored for every analysis" },
  { value: "10", label: "Agent stages", detail: "from your paste to finished rewrites" },
  { value: "3", label: "Rewrite variants", detail: "each re-scored on the same rubric" },
];

// Illustrative bar heights for the preview chart (your listing vs competitors).
const BARS = [62, 38, 41, 55, 70, 48, 66, 52, 74, 58, 45, 80, 61, 69, 50, 77, 57, 88, 64, 72];

export default async function Landing() {
  // Signed-in visitors go straight to the app instead of the login form.
  const signedIn = Boolean((await cookies()).get(SESSION_COOKIE));
  const ctaHref = signedIn ? "/app" : "/login?next=/app";
  const ctaLabel = signedIn ? "Open ListingIQ" : "Log in";

  return (
    <div className="min-h-screen flex flex-col">
      <header className="site-header">
        <div className="header-inner">
          <Link href="/" className="brand-lockup">
            <div className="brand-mark">
              <BarChart3 size={21} strokeWidth={2.5} aria-hidden="true" />
            </div>
            <div>
              <strong>ListingIQ</strong>
              <span>PRODUCT INTELLIGENCE</span>
            </div>
          </Link>

          <nav className="header-nav" aria-label="Main navigation">
            <a href="#example">Example</a>
            <a href="#how-it-works">How it works</a>
            <a href="#why">Why ListingIQ</a>
          </nav>

          <div className="header-actions">
            <Link href={ctaHref} className="header-cta">
              {signedIn ? ctaLabel : "Get started"} <ArrowRight size={15} />
            </Link>
          </div>
        </div>
      </header>

      <main className="flex-1 w-full">
        <section id="overview" className="hero">
          <span className="shape shape-arc" aria-hidden="true" />
          <span className="shape shape-dome" aria-hidden="true" />
          <span className="shape shape-cube" aria-hidden="true" />
          <span className="shape shape-cone" aria-hidden="true" />

          <div className="hero-copy">
            <div className="eyebrow"><span className="eyebrow-dot" /> FOR ECOMMERCE SELLERS</div>
            <h1>
              Beat the competition
              <span>with better content.</span>
            </h1>
            <p className="hero-description">
              Write product pages your customers actually want to read, and win the sale over your competitors.
            </p>
            <Link href={ctaHref} className="dark-action">
              {signedIn ? "START NOW" : "TRY IT NOW"}
            </Link>
          </div>

          <div id="report-preview" className="hero-board" aria-label="Illustrative report preview">
            <span className="shape shape-donut" aria-hidden="true" />
            <span className="shape shape-dot" aria-hidden="true" />

            <div className="board-bar">
              <strong>ListingIQ</strong>
              <span><small>Report</small>Illustrative preview</span>
            </div>

            <div className="board-feature">
              <span>Competitive position</span>
              <strong>Find your edge</strong>
              <i aria-hidden="true" />
            </div>

            <div className="board-chart">
              <div className="board-chart-head">
                <div><span>Listing dimensions</span><strong>You vs top 10</strong></div>
                <em>Measured</em>
              </div>
              <div className="board-bars" aria-hidden="true">
                {BARS.map((h, i) => (
                  <i key={i} style={{ height: `${h}%` }} className={i % 4 === 1 ? "bar-muted" : undefined} />
                ))}
              </div>
            </div>

            <div className="board-stats">
              <div className="stat-tile"><span>Competitors</span><strong>10</strong></div>
              <div className="stat-tile"><span>Rubric</span><strong>8–12 dims</strong></div>
              <div className="stat-tile"><span>Rewrites</span><strong>3</strong></div>
            </div>

            <div className="board-float">
              <span>Next steps</span>
              <strong>Quick wins <b>Prioritized</b></strong>
            </div>
          </div>
        </section>

        <section id="example" className="landing-section example-section">
          <div className="landing-heading">
            <h2>See it in action <span>on a real listing</span></h2>
            <p>One real analysis, step by step: a creatine powder checked against the 10 Amazon listings it competes with.</p>
          </div>
          <ExampleWalkthrough />
        </section>

        <section id="why" className="intro-section">
          <div className="intro-mark" aria-hidden="true"><BarChart3 size={26} strokeWidth={2.5} /></div>
          <h2>
            Discover the power of
            <br />
            competitor-backed <span>listing insights</span>
          </h2>
          <p>
            ListingIQ finds the products your customers compare you with, scores every one of them on the same
            rubric as yours, and shows exactly where your content wins and where it falls short.
          </p>
        </section>

        <section className="facts-band" aria-label="What every analysis includes">
          <div className="facts-inner">
            {FACTS.map((f) => (
              <div key={f.label} className="fact">
                <strong>{f.value}</strong>
                <p><b>{f.label}</b> {f.detail}</p>
              </div>
            ))}
          </div>
        </section>

        <section id="how-it-works" className="landing-section">
          <div className="landing-heading">
            <h2>Three simple steps <span>to better content</span></h2>
            <p>No setup, no integrations. Paste a listing and get a full competitive report in about a minute.</p>
          </div>
          <ol className="landing-steps">
            {STEPS.map(({ icon: Icon, title, body }, i) => (
              <li key={title} className={i === 0 ? "landing-card landing-card-featured" : "landing-card"}>
                <div className="landing-card-top">
                  <span className="form-icon"><Icon size={17} aria-hidden="true" /></span>
                  <span className="landing-step-num">0{i + 1}</span>
                </div>
                <h3>{title}</h3>
                <p>{body}</p>
              </li>
            ))}
          </ol>
        </section>

        <section className="landing-cta">
          <span className="shape shape-dome-gold" aria-hidden="true" />
          <span className="shape shape-arc-small" aria-hidden="true" />
          <span className="shape shape-cube-small" aria-hidden="true" />
          <span className="shape shape-pie" aria-hidden="true" />
          <h2>Ready to beat <span>the competition?</span></h2>
          <p>Give your customers better content than anyone else, backed by what your competitors actually publish.</p>
          <Link href={ctaHref} className="dark-action">
            {ctaLabel.toUpperCase()}
          </Link>
        </section>
      </main>

      <footer className="site-footer">
        <p><span className="footer-mark">L</span> ListingIQ <span>Competitive intelligence for better product listings</span></p>
      </footer>
    </div>
  );
}
