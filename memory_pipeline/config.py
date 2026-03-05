"""
Configuration for the memory pipeline.

All paths, thresholds, API endpoints, and tuning parameters in one place.
Environment variables override defaults for portability.
"""

import os
from pathlib import Path

# ── Paths ──────────────────────────────────────────────────────────────────────
WORKSPACE = Path(os.environ.get("MEMORY_WORKSPACE", Path.home() / "clawd"))
MEMORY_DIR = WORKSPACE / "memory"
MEMORY_MD = WORKSPACE / "MEMORY.md"
REFERENCE_DIR = MEMORY_DIR / "reference"
ARCHIVE_DIR = MEMORY_DIR / "archive"
SQLITE_DB = Path(os.environ.get(
    "MEMORY_SQLITE_DB",
    Path.home() / ".openclaw" / "memory" / "main.sqlite"
))
SESSIONS_DIR = Path(os.environ.get(
    "MEMORY_SESSIONS_DIR",
    Path.home() / ".openclaw" / "agents" / "main" / "sessions"
))

# ── Embedding config (LM Studio, local) ───────────────────────────────────────
LM_STUDIO_URL = os.environ.get(
    "MEMORY_EMBEDDING_URL",
    "http://localhost:1234/v1/embeddings"
)
EMBEDDING_MODEL = os.environ.get(
    "MEMORY_EMBEDDING_MODEL",
    "text-embedding-qwen3-embedding-0.6b"
)
EMBEDDING_DIMS = int(os.environ.get("MEMORY_EMBEDDING_DIMS", "1024"))

# ── LLM config (Anthropic API) ────────────────────────────────────────────────
ANTHROPIC_MODEL = os.environ.get("MEMORY_LLM_MODEL", "claude-opus-4-6")
LLM_MAX_TOKENS = int(os.environ.get("MEMORY_LLM_MAX_TOKENS", "4096"))

# Auth profile path (OpenClaw stores API keys here, not in env vars)
AUTH_PROFILES = Path(os.environ.get(
    "MEMORY_AUTH_PROFILES",
    Path.home() / ".openclaw" / "agents" / "main" / "agent" / "auth-profiles.json"
))
AUTH_PROFILE_NAME = os.environ.get("MEMORY_AUTH_PROFILE", "anthropic:manual")

# ── Thresholds ─────────────────────────────────────────────────────────────────
NOVELTY_THRESHOLD = float(os.environ.get("MEMORY_NOVELTY_THRESHOLD", "0.60"))
DUPLICATE_THRESHOLD = float(os.environ.get("MEMORY_DUPLICATE_THRESHOLD", "0.85"))
PROMOTION_THRESHOLD = float(os.environ.get("MEMORY_PROMOTION_THRESHOLD", "0.70"))

# ── Chunking ───────────────────────────────────────────────────────────────────
CHUNK_SIZE_CHARS = 1600        # ~400 tokens per chunk
CHUNK_OVERLAP_CHARS = 320      # ~80 token overlap between chunks

# ── Rate limiting ──────────────────────────────────────────────────────────────
EMBEDDING_BATCH_SIZE = 32      # Max texts per embedding API call
LLM_RETRY_COUNT = 1            # Retry failed LLM calls once

# ── Logging ────────────────────────────────────────────────────────────────────
LOG_TIMESTAMP_FMT = "%Y-%m-%d %H:%M:%S"
