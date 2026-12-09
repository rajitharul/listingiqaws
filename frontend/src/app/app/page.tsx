"use client";

import { useState } from "react";
import Header from "@/components/Header";
import ListingInputForm from "@/components/ListingInputForm";
import CompetitorCards from "@/components/CompetitorCards";
import DataProvenance from "@/components/DataProvenance";
import CompetitorAnalysisPanel from "@/components/CompetitorAnalysisPanel";
import BenchmarkPanel from "@/components/BenchmarkPanel";
import ScoreMatrix from "@/components/ScoreMatrix";
import RadarChartComponent from "@/components/RadarChart";
import RecommendationPanel from "@/components/RecommendationPanel";
import RewritePanel from "@/components/RewritePanel";
import FeedbackPanel from "@/components/FeedbackPanel";
import AgentVisualizer from "@/components/AgentVisualizer";
import LoadingOverlay from "@/components/LoadingOverlay";
import { runPipelineStream } from "@/lib/api";
import type { ListingInput, FullPipelineResponse } from "@/types";

export default function Home() {
  const [isLoading, setIsLoading] = useState(false);
  const [result, setResult] = useState<FullPipelineResponse | null>(null);
  const [listingInput, setListingInput] = useState<ListingInput | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [completedNodes, setCompletedNodes] = useState<string[]>([]);
  // The result is in; the overlay plays its finale before stepping aside.
  const [finished, setFinished] = useState(false);

  const handleSubmit = async (input: ListingInput) => {
    setIsLoading(true);
    setFinished(false);
    setError(null);
    setListingInput(input);
    setCompletedNodes([]);
    try {
      const response = await runPipelineStream(input, (node) => {
        setCompletedNodes((prev) => [...prev, node]);
      });
      setResult(response);
      setFinished(true);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Pipeline failed. Check that the backend is running."
      );
      setIsLoading(false);
      setCompletedNodes([]);
    }
  };

  const handleCrewDone = () => {
    setIsLoading(false);
    setFinished(false);
    setCompletedNodes([]);
  };

  return (
    <div className="min-h-screen flex flex-col">
      <Header />
      <LoadingOverlay
        isVisible={isLoading}
        completedNodes={completedNodes}
        subject={listingInput?.product_title}
        finished={finished}
        onDone={handleCrewDone}
      />

      <main className="flex-1 max-w-7xl mx-auto w-full px-5 sm:px-8 py-8 sm:py-12">
        <div className="space-y-12 sm:space-y-16">
          {/* Input form */}
          <section id="analyze" className="analyze-section">
            <div className="section-heading">
              <div><span className="section-kicker">YOUR NEXT BEST MOVE</span><h2>Start with a product listing</h2></div>
              <p>Paste the details you have. ListingIQ will take it from there.</p>
            </div>
            <ListingInputForm onSubmit={handleSubmit} isLoading={isLoading} />
          </section>

          {/* Error */}
          {error && (
            <div className="glass-card p-6 border-[var(--score-low)]/30 bg-[var(--score-low)]/5">
              <p className="text-sm text-[var(--score-low)]">{error}</p>
            </div>
          )}

          {/* Results */}
          {result && listingInput && (
            <>
              {/* Overall score hero */}
              <div className="glass-card p-8 text-center result-hero">
                <p className="text-sm text-[var(--text-muted)] mb-2">
                  Your Overall Score
                </p>
                <div className="flex items-center justify-center gap-3">
                  <span
                    className="text-6xl font-black"
                    style={{
                      color:
                        result.scores.overall_score >= 7.5
                          ? "var(--score-high)"
                          : result.scores.overall_score >= 5
                            ? "var(--score-mid)"
                            : "var(--score-low)",
                    }}
                  >
                    {result.scores.overall_score.toFixed(1)}
                  </span>
                  <span className="text-2xl text-[var(--text-muted)]">
                    /10
                  </span>
                </div>
                <p className="text-sm text-[var(--text-muted)] mt-2">
                  Percentile{" "}
                  <span className="font-bold text-[var(--foreground)]">
                    P{result.scores.percentile}
                  </span>{" "}
                  &middot; {result.category.vertical} &rarr; {result.category.subcategory}
                </p>
                <p className="text-xs text-[var(--text-muted)] mt-1">
                  &ldquo;{listingInput.product_title}&rdquo;
                </p>
                {/* The score is derived entirely from the competitor set, so its
                    provenance belongs next to the number itself, not only in
                    the competitor section further down. */}
                <div className="mt-4 max-w-xl mx-auto">
                  <DataProvenance data={result.competitors} />
                </div>
              </div>

              {/* Agent Pipeline Visualizer */}
              {result.agent_trace && (
                <AgentVisualizer trace={result.agent_trace} />
              )}

              {/* Competitor listings */}
              <CompetitorCards data={result.competitors} />

              {/* The measured benchmark the score is derived from */}
              <BenchmarkPanel
                primary={result.competitor_benchmark}
                wide={result.competitor_benchmark_all}
                scores={result.scores}
              />

              {/* Competitor analysis */}
              <CompetitorAnalysisPanel analysis={result.competitor_analysis} />

              {/* Score matrix + Radar side by side */}
              <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
                <div className="lg:col-span-2">
                  <ScoreMatrix scores={result.scores} />
                </div>
                <div>
                  <RadarChartComponent scores={result.scores} />
                </div>
              </div>

              {/* Recommendations */}
              <RecommendationPanel recommendations={result.recommendations} />

              {/* Rewrites */}
              <RewritePanel
                rewrites={result.rewrites}
                originalTitle={result.parsed_listing.original_title}
                originalBullets={result.parsed_listing.original_bullets}
                originalDescription={result.parsed_listing.original_description}
              />

              {/* Feedback & Memory */}
              <FeedbackPanel
                listingInput={listingInput}
                memoryContext={[]}
              />
            </>
          )}
        </div>
      </main>

      {/* Footer */}
      <footer className="site-footer">
        <p><span className="footer-mark">L</span> ListingIQ <span>Competitive intelligence for better product listings</span></p>
      </footer>
    </div>
  );
}
