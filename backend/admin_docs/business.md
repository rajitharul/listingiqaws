# Business use case

## The one-line version

**Before you publish a product listing, find out whether it is good enough to win
against the listings it will sit next to, and get a better one written for you.**

## The problem

A seller writes a listing, publishes it, and hopes. Nobody tells them whether it
is good, and they cannot easily see what "good" looks like in their own
subcategory.

| What sellers face | What ListingIQ does instead |
|---|---|
| Listings are written on gut feeling | Scores every dimension against the real top competitors |
| A listing consultant costs roughly $500–2,000 per product and takes 1–2 weeks | Delivers the analysis in about a minute |
| Sellers cannot see their own blind spots | Shows what most top sellers do that this listing does not |
| Generic tools give vague advice ("add more keywords") | Gives exact copy to paste, with the competitors that do it named |
| Every category has its own rules | Uses a weighted rubric per subcategory |

## Who it is for

- **Marketplace sellers** (Amazon and others) launching or fixing a listing
- **Shopify and direct-to-consumer brands** competing with marketplace sellers
  and other brand stores
- **Agencies** managing listings for many brands and products
- **Brands entering a new country**: the market setting (`us`, `gb`, `lk` …)
  changes where competitors are searched for, because Sri Lanka's competitors are
  not the US's

## What the user gets from one analysis

1. **A score from 0 to 10 on each dimension** of a category-specific rubric,
   with an overall score.
2. **A percentile against measured competitors**, shown two ways:
   - against competitors on the *same platform* (the headline), and
   - against *every competitor found*, across platforms.
3. **Competitive patterns**: which keywords, claims and trust signals the top
   sellers use, counted from their listings, with the brands named.
4. **Prioritised recommendations**: quick wins and strategic moves, each with the
   copy to add and the evidence behind it.
5. **Three rewritten listings**: keyword-optimised, benefit-led and
   trust-forward, each scored by the same scorer used on competitors.
6. **Provenance** for every competitor: where it was found, its URL, its
   platform, and whether its page could be read.

## Typical scenarios

| Scenario | How ListingIQ is used |
|---|---|
| Pre-launch check | Paste the draft listing; fix the gaps before it goes live |
| Underperforming listing | Find which dimensions lose to competitors, and by how much |
| Agency audit | Run the client's products, export the gaps as a work list |
| New market | Re-run with a different market to see local competitors |
| Competitor research only | Use **Competitor Scout** to see who the real rivals are |

## Verticals covered today

Rubrics are pre-built for **supplements** and **skincare**:

- Supplements: Magnesium Glycinate, Creatine Monohydrate, Probiotic Capsules,
  Vitamin D3 + K2, Collagen Peptides
- Skincare: Vitamin C Serum, Retinol Serum, Hyaluronic Acid Serum,
  Sunscreen SPF 50, Niacinamide Serum

For any other product the classifier has the model generate a rubric on the fly
(falling back to a generic one if that fails), so it still works, but with less
tuned criteria. Adding a vertical properly means writing rubric files, not
changing code.

## The promise: measured, not estimated

The product sells a number, so every number it shows is either **computed from
real data** or **clearly labelled as a projection**. This is the core of the
product's credibility and the main thing that separates it from "ask a chatbot
to grade my listing".

- Competitors are real listings found by search and read from their own pages.
- The benchmark is the measured average of scoring those competitors on the same
  rubric, not a model's guess of what an average would be.
- Counts such as "8 of 10 competitors mention third-party testing" are counted
  in code.
- Rewrite scores are measured by re-scoring the rewrites, not reported by the
  model that wrote them.
- When live data is unavailable, the result says so on screen.

## Honest limits to know before selling it

- **Rewrites improve listings but do not always beat the market.** In one
  measured case the rewrites moved a listing from 3.1 to about 5.0, while the
  competitor average was 6.5. The model had claimed 8.5–9.2 for its own rewrites
  before scores were verified.
- **A "top 10" can contain fewer than 10 brands.** Sizes and flavours are
  separate listings; duplicates are removed before scoring.
- **Some competitor pages cannot be read.** They are shown but excluded from the
  benchmark, so a run can be benchmarked on fewer than 10.
- **Cost per run.** The investor brief says "under $1" per analysis. An older
  "$0.03 per analysis" figure in the README was never verified and should not be
  quoted.

## Naming

The investor brief calls the product **Contrem Analyser**. The application and
codebase call it **ListingIQ**. Pick one before showing both in the same
meeting.

## Commercial controls already built

- Accounts with roles; every customer has their own limits.
- Per-account daily token budgets and a service-wide daily ceiling, so cost is
  bounded per customer and overall.
- API keys per account for programmatic use, drawing on the same budget.
- Shared caches per subcategory, so repeat analyses in a popular subcategory are
  much cheaper than the first. That is where the unit economics come from.
