# Agent Memory Architecture

**Optimized memory architecture for LLM agents** — flat-file hierarchy + hybrid search + automated extraction/consolidation pipelines.

> 📖 **Live reference:** [agent-memory.bruegs.com](https://agent-memory.bruegs.com)

## Why This Exists

Every LLM agent — from coding assistants to autonomous researchers — hits the same wall: how do you give an agent durable, searchable, editable memory that persists across sessions without drowning it in tokens?

The industry is converging on a single insight: **the best memory is text the agent can read AND write.**

This repository contains:

1. **The architecture** — a flat-file memory hierarchy with hybrid BM25 + vector search
2. **The memory_pipeline tool** — automated extraction and consolidation pipelines
3. **Benchmarks** — measured improvements from optimizing the configuration
4. **Implementation guides** — for OpenClaw, Claude Code, Claude API, and generic frameworks

## Architecture Overview

```
Memory Hierarchy:
├── MEMORY.md              # Curated long-term pointers (always injected)
├── memory/YYYY-MM-DD.md   # Daily logs (append-only, read today+yesterday)
├── memory/reference/      # Detailed docs (loaded on demand via search)
└── memory/entities/       # Optional: one file per key entity

Search Layer:
├── sqlite-vec             # Vector similarity (embeddings)
├── BM25 full-text         # Keyword matching
└── Hybrid merge           # 0.6 vector + 0.4 BM25 weighted combination

Automation:
├── Daily extraction       # Session transcripts → novel facts → daily log
└── Weekly consolidation   # Cluster duplicates → merge → promote to MEMORY.md
```

### Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| **Flat files over databases** | 74% on LoCoMo benchmark with files alone. Human-editable, git-trackable, zero infrastructure. |
| **Hybrid search (BM25 + vector)** | Neither alone is sufficient. BM25 catches exact terms vectors miss; vectors capture semantic meaning. |
| **Local embeddings** | Qwen3 Embedding 0.6B runs locally — free, fast, competitive with commercial APIs. |
| **Automated pipelines** | Embeddings handle SELECTION (fast, free, deterministic). LLM handles UNDERSTANDING (smart, accurate). |

## Quick Start

### 1. Set Up the Memory Hierarchy

```bash
mkdir -p memory/reference memory/entities memory/archive
touch MEMORY.md
```

### 2. Configure Hybrid Search

The optimal configuration (benchmarked):

- **Hybrid weights:** 0.6 vector / 0.4 BM25
- **Score threshold:** minScore 0.25
- **Embedding model:** Any model works — we use Qwen3 Embedding 0.6B (1024 dims, local via LM Studio)
- **Index workspace files:** Add TOOLS.md, USER.md, SOUL.md alongside memory/ for +87-113% recall improvement
- **MMR / Temporal decay:** Disable for corpora under ~500 files

### 3. Install the Memory Pipeline

```bash
cd memory_pipeline
pip install -r requirements.txt
```

### 4. Configure Environment

```bash
# Required: Anthropic API key for fact extraction
export ANTHROPIC_API_KEY="sk-ant-..."

# Optional: customize paths (defaults work with OpenClaw)
export MEMORY_WORKSPACE="$HOME/my-agent-workspace"
export MEMORY_EMBEDDING_URL="http://localhost:1234/v1/embeddings"
export MEMORY_EMBEDDING_MODEL="text-embedding-qwen3-embedding-0.6b"
export MEMORY_LLM_MODEL="claude-opus-4-6"
```

### 5. Run the Pipelines

```bash
# Daily: extract novel facts from session transcripts
python -m memory_pipeline extract

# Weekly: consolidate, deduplicate, and promote memories
python -m memory_pipeline consolidate --apply

# Check corpus health
python -m memory_pipeline status
```

## The Memory Pipeline

### Daily Extraction

The extraction pipeline scans session transcripts and finds **novel** information not already in your memory corpus:

1. **Scan** session JSONL files for the target date
2. **Chunk** conversation text into ~400-token segments
3. **Embed** each chunk via local embedding model (Qwen3 0.6B)
4. **Compare** against existing memory embeddings
5. **Filter** novel chunks (max cosine similarity < 0.60)
6. **Extract** durable facts using Claude Opus — decisions, preferences, configs, key facts
7. **Write** to daily memory log with category prefixes: `[decision]`, `[preference]`, `[fact]`, `[config]`

```bash
# Extract from today's sessions
python -m memory_pipeline extract

# Extract from a specific date
python -m memory_pipeline extract --date 2026-03-01

# Preview without writing
python -m memory_pipeline extract --dry-run
```

### Weekly Consolidation

The consolidation pipeline deduplicates and promotes memories:

1. **Load** all memory chunk embeddings from SQLite
2. **Build** pairwise similarity matrix (filter same-file chunk overlaps)
3. **Cluster** near-duplicates (cosine > 0.85) using greedy clustering
4. **Identify** promotion candidates — daily log entries not yet in MEMORY.md
5. **Consolidate** via Claude Opus — merge overlaps, resolve contradictions
6. **Report** to `memory/reference/consolidation-YYYY-MM-DD.md`
7. **Promote** high-value entries to MEMORY.md (with `--apply`)

```bash
# Report only (no changes)
python -m memory_pipeline consolidate

# Auto-apply safe promotions
python -m memory_pipeline consolidate --apply

# Preview without writing
python -m memory_pipeline consolidate --dry-run
```

### Trigger Architecture

```
Session Start  → extract (background, ~15-30s)
4:30 AM daily  → memory-hygiene (archive, validate, budget)
5:00 AM daily  → memory-extraction (scan sessions → extract facts)
Sunday 7:30 AM → memory-consolidation (cluster → dedup → promote)
```

**Key principle:** Every session start triggers extraction from the previous session. Daily and weekly crons are the safety net.

### Why Hybrid (Embeddings + LLM)?

- **Pure embeddings** can't distinguish "loves React" from "hates React" — both embed similarly
- **Pure LLM** is expensive and slow for scanning large corpora
- **Hybrid:** embeddings do cheap bulk filtering, LLM does precise understanding on filtered candidates
- Same architecture as [Mem0](https://arxiv.org/abs/2504.19413) (26% above competitors in benchmarks) but with flat-file storage

## Benchmark Results

After optimizing hybrid search and indexing workspace files:

| Query | Before | After | Improvement |
|-------|--------|-------|-------------|
| "user preferences and context" | 0.351 | 0.655 | **+87%** |
| "sub-agent spawn rules" | 0.366 | 0.778 | **+113%** |
| Average top score (all queries) | 0.549 | 0.611 | **+11%** |
| Average unique files per query | 3.4 | 4.4 | **+29%** |

Key optimizations that drove these improvements:
- Adding workspace files (TOOLS.md, USER.md, SOUL.md) to the search index
- Hybrid search with 0.6/0.4 vector/BM25 weighting
- Score threshold of 0.25 (low enough for tangential hits, high enough for noise filtering)

See [docs/benchmarks.md](docs/benchmarks.md) for full methodology.

## Configuration Reference

All settings are configurable via environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `MEMORY_WORKSPACE` | `~/clawd` | Root workspace directory |
| `MEMORY_SQLITE_DB` | `~/.openclaw/memory/main.sqlite` | SQLite memory database |
| `MEMORY_SESSIONS_DIR` | `~/.openclaw/agents/main/sessions` | Session transcript directory |
| `MEMORY_EMBEDDING_URL` | `http://localhost:1234/v1/embeddings` | Embedding API endpoint |
| `MEMORY_EMBEDDING_MODEL` | `text-embedding-qwen3-embedding-0.6b` | Embedding model name |
| `MEMORY_EMBEDDING_DIMS` | `1024` | Embedding dimensions |
| `MEMORY_LLM_MODEL` | `claude-opus-4-6` | LLM model for extraction/consolidation |
| `MEMORY_LLM_MAX_TOKENS` | `4096` | Max response tokens |
| `MEMORY_NOVELTY_THRESHOLD` | `0.60` | Max sim for a chunk to be "novel" |
| `MEMORY_DUPLICATE_THRESHOLD` | `0.85` | Min sim to consider duplicates |
| `MEMORY_PROMOTION_THRESHOLD` | `0.70` | Min sim to MEMORY.md to skip promotion |
| `ANTHROPIC_API_KEY` | — | Anthropic API key (required) |

## SOTA Comparison

| Feature | This Architecture | ChatGPT | Claude API | Mem0 | Letta |
|---------|------------------|---------|------------|------|-------|
| Storage | Flat files + SQLite | Opaque cloud | Files (your infra) | Vector DB + graph | Files + SQLite |
| Search | ✓ Hybrid BM25+vector | Proprietary | Tool-based | ✓ Vector + graph | ✓ Archival search |
| Auto-extraction | ✓ Hybrid pipeline | ✓ Automatic | ◐ Agent-driven | ✓ Automatic | ✓ Automatic |
| Consolidation | ✓ Weekly automated | ✓ Background | ✕ Manual | ✓ Automatic | ✓ Automatic |
| Human-editable | ✓ Plain markdown | ✕ Opaque | ✓ Your files | ✕ DB records | ◐ JSON files |
| Fully local | ✓ Yes | ✕ Cloud-only | ◐ API calls | ◐ Self-hostable | ✓ Self-hostable |
| Infrastructure | ✓ Zero (files only) | N/A (hosted) | Low (API) | Medium (DB + API) | Low (server) |

## Examples

- [`examples/openclaw-config.json5`](examples/openclaw-config.json5) — OpenClaw memory search configuration
- [`examples/claude-code/CLAUDE.md`](examples/claude-code/CLAUDE.md) — Example CLAUDE.md for Claude Code
- [`examples/generic/memory-hierarchy.md`](examples/generic/memory-hierarchy.md) — Memory file structure template

## Key References

- [Benchmarking AI Agent Memory](https://www.letta.com/blog/benchmarking-ai-agent-memory) — Letta, Feb 2026
- [A-MEM: Agentic Memory for LLMs](https://arxiv.org/abs/2502.12110) — NeurIPS 2025
- [Mem0: Scalable Long-Term Memory for AI Agents](https://arxiv.org/abs/2504.19413) — arXiv 2025
- [Effective Context Engineering for AI Agents](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents) — Anthropic
- [SimpleMem: Efficient Lifelong Memory](https://github.com/aiming-lab/SimpleMem) — 64% improvement over Claude-Mem
- [Claude Memory Tool Documentation](https://docs.anthropic.com/en/docs/agents-and-tools/tool-use/memory-tool) — Anthropic

## License

MIT — see [LICENSE](LICENSE)
