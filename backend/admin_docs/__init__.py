"""
Internal documentation shown only to administrators at /admin/docs.

Each page is a Markdown file in this folder, listed in PAGES in display order.
The backend serves them behind AdminDep rather than bundling them into the
frontend, because anything in the frontend's JavaScript is downloadable by
anyone who can load the site.
"""
from __future__ import annotations

from pathlib import Path

_DIR = Path(__file__).parent

# slug -> (title, one-line summary). Order here is the order in the sidebar.
PAGES: dict[str, tuple[str, str]] = {
    "architecture": ("System architecture", "Services, request flow, data stores and deployment."),
    "business": ("Business use case", "Who it is for, the problem, and what the product promises."),
    "langgraph": ("LangGraph in ListingIQ", "The concepts that matter and how this system uses them."),
    "agentcore": ("AgentCore in ListingIQ", "AWS AgentCore Runtime, Memory and Observability: concepts and how they are used here."),
    "dev-notes": ("Developer notes", "Conventions, gotchas, testing and known gaps."),
    "tuning": ("Agent tuning", "Reviewing agent outputs, feedback, golden cases and what comes next."),
}


def list_pages() -> list[dict]:
    return [{"slug": s, "title": t, "summary": d} for s, (t, d) in PAGES.items()]


def get_page(slug: str) -> dict | None:
    # Only slugs in PAGES resolve, so a crafted slug cannot read other files.
    if slug not in PAGES:
        return None
    title, summary = PAGES[slug]
    markdown = (_DIR / f"{slug}.md").read_text(encoding="utf-8")
    return {"slug": slug, "title": title, "summary": summary, "markdown": markdown}
