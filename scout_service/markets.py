"""
Where the shopper is searching from.

Competitors are per market: a seller in Sri Lanka competes with what a shopper
in Sri Lanka finds, not with what Google shows someone in the US. The market
sets Google's country (`gl`) and interface language (`hl`), and tells both
models which country they are writing searches for and judging rivals in.

A code not listed here is still accepted and passed to Google as-is; it just
has no friendly name and searches in English.
"""
from __future__ import annotations

# code (Serper `gl`) -> (country name, Serper `hl`, language name for the prompt)
MARKETS: dict[str, tuple[str, str, str]] = {
    "us": ("United States", "en", "English"),
    "gb": ("United Kingdom", "en", "English"),
    "ca": ("Canada", "en", "English"),
    "au": ("Australia", "en", "English"),
    "nz": ("New Zealand", "en", "English"),
    "ie": ("Ireland", "en", "English"),
    "in": ("India", "en", "English"),
    "lk": ("Sri Lanka", "en", "English"),
    "pk": ("Pakistan", "en", "English"),
    "bd": ("Bangladesh", "en", "English"),
    "sg": ("Singapore", "en", "English"),
    "my": ("Malaysia", "en", "English"),
    "ph": ("Philippines", "en", "English"),
    "ae": ("United Arab Emirates", "en", "English"),
    "sa": ("Saudi Arabia", "ar", "Arabic or English"),
    "za": ("South Africa", "en", "English"),
    "de": ("Germany", "de", "German"),
    "fr": ("France", "fr", "French"),
    "es": ("Spain", "es", "Spanish"),
    "it": ("Italy", "it", "Italian"),
    "nl": ("Netherlands", "nl", "Dutch"),
    "mx": ("Mexico", "es", "Spanish"),
    "br": ("Brazil", "pt", "Portuguese"),
    "jp": ("Japan", "ja", "Japanese"),
}


def normalise(code: str) -> str:
    code = (code or "").strip().lower()
    # Google calls the UK "gb"; people type "uk".
    return "gb" if code == "uk" else code


def name_for(code: str) -> str:
    code = normalise(code)
    return MARKETS[code][0] if code in MARKETS else code.upper() or "United States"


def language_for(code: str) -> str:
    """Serper `hl` for this market."""
    return MARKETS.get(normalise(code), ("", "en", ""))[1]


def search_language_for(code: str) -> str:
    """The language shoppers there search in, as words for the prompt."""
    return MARKETS.get(normalise(code), ("", "", "English"))[2]
