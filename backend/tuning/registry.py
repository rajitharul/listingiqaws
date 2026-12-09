"""
Which pipeline step belongs to which tunable unit, and what it reads.

A *unit* is what guidelines attach to. Most steps are their own unit. The three
scoring steps share one unit, `scoring`: competitors, rewrites and the user's
listing must be scored by the same rules, or comparing their scores is
meaningless. `competitor_scout` maps to `scout`, the separate scout service.

`reads` lists the state keys the node uses, so the review screen shows the
agent's actual input rather than the whole state.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Step:
    unit: str
    label: str
    reads: tuple[str, ...]
    high_risk: bool = False


STEPS: dict[str, Step] = {
    "input_parser": Step("input_parser", "Input parser", ("listing_input",)),
    "category_classifier": Step("category_classifier", "Category classifier", ("parsed_listing",)),
    "competitor_scout": Step("scout", "Competitor scout", ("listing_input", "parsed_listing", "category"),
                             high_risk=True),
    "competitor_analyzer": Step("competitor_analyzer", "Competitor analyzer",
                                ("competitor_scout_result", "rubric")),
    "competitor_scorer": Step("scoring", "Competitor scorer", ("competitor_scout_result", "rubric"),
                              high_risk=True),
    "listing_analyzer": Step("listing_analyzer", "Listing analyzer", ("parsed_listing", "rubric")),
    "benchmark_scorer": Step("scoring", "Benchmark scorer",
                             ("parsed_listing", "rubric", "listing_analysis", "competitor_analysis",
                              "competitor_benchmark", "competitor_benchmark_all"),
                             high_risk=True),
    "recommendation_engine": Step("recommendation_engine", "Recommendation engine",
                                  ("parsed_listing", "rubric", "scores", "competitor_analysis")),
    "rewrite_generator": Step("rewrite_generator", "Rewrite generator",
                              ("parsed_listing", "scores", "recommendations", "competitor_analysis")),
    "rewrite_verifier": Step("scoring", "Rewrite verifier",
                             ("rewrites", "rubric", "competitor_benchmark", "competitor_benchmark_all"),
                             high_risk=True),
}

UNITS: tuple[str, ...] = tuple(dict.fromkeys(s.unit for s in STEPS.values()))
