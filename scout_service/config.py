"""Environment for the scout service. Read once at import."""
from __future__ import annotations

import os
import pathlib

from dotenv import load_dotenv

load_dotenv(pathlib.Path(__file__).resolve().parent / ".env")

HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8200"))

# Shared secret every caller sends as `X-Scout-Key`. Empty refuses every
# request: the service spends money per call, so it fails closed.
SCOUT_SERVICE_KEY = os.getenv("SCOUT_SERVICE_KEY", "")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
# Writing searches is easy; judging which of 50 products is a real rival is not.
SCOUT_QUERY_MODEL = os.getenv("SCOUT_QUERY_MODEL", "gpt-4o-mini")
SCOUT_RERANK_MODEL = os.getenv("SCOUT_RERANK_MODEL", "gpt-4o")
LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", "60"))
LLM_MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "2"))

SERPER_API_KEY = os.getenv("SERPER_API_KEY", "")
SERPER_BASE_URL = os.getenv("SERPER_BASE_URL", "https://google.serper.dev")
SERPER_TIMEOUT_SECONDS = float(os.getenv("SERPER_TIMEOUT_SECONDS", "20"))
SERPER_RESULTS_PER_QUERY = int(os.getenv("SERPER_RESULTS_PER_QUERY", "20"))

# How many shopper searches to write, and how many products the reranker sees.
SCOUT_QUERY_COUNT = int(os.getenv("SCOUT_QUERY_COUNT", "8"))
SCOUT_POOL_MAX = int(os.getenv("SCOUT_POOL_MAX", "50"))
# No single storefront may fill the final set.
SCOUT_MAX_PER_DOMAIN = int(os.getenv("SCOUT_MAX_PER_DOMAIN", "4"))
