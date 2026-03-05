# Architecture

> Full interactive reference: [agent-memory.bruegs.com](https://agent-memory.bruegs.com)

## Design Philosophy

The architecture is built on three pillars:

1. **Files the agent can read AND write** — not opaque embeddings, not locked databases
2. **Hybrid search** — combining BM25 keyword matching with vector similarity for best-of-both retrieval
3. **Automated maintenance** — embeddings for cheap bulk filtering, LLMs for precise understanding

## Memory Hierarchy

```
workspace/
├── MEMORY.md                  # Curated long-term pointers (always loaded at session start)
├── USER.md                    # User preferences and context
├── TOOLS.md                   # Available tools and capabilities
├── SOUL.md                    # Agent persona and behavior guidelines
├── memory/
│   ├── YYYY-MM-DD.md          # Daily logs (append-only)
│   ├── reference/             # Detailed documents (loaded on demand)
│   │   ├── project-foo.md
│   │   └── consolidation-YYYY-MM-DD.md
│   ├── entities/              # One file per key entity (optional)
│   │   ├── project-foo.md
│   │   └── person-alice.md
│   └── archive/               # Old daily logs moved here
└── sessions/                  # Session transcripts (JSONL)
```

### Layer Details

| Layer | Scope | Loading Strategy | Write Pattern |
|-------|-------|-----------------|---------------|
| **MEMORY.md** | Global pointers | Always injected at session start | Agent updates during session |
| **Daily logs** | Day-specific facts | Today + yesterday auto-loaded | Append-only during session |
| **Reference docs** | Topic-specific detail | On-demand via search | Written when topic grows beyond daily log |
| **Entity files** | Per-entity knowledge | On-demand via search | Created for frequently-referenced entities |
| **Session transcripts** | Raw conversation | Searchable via hybrid index | Written by the agent framework |

## Search Architecture

### Hybrid BM25 + Vector Search

Neither keyword search nor vector search alone is sufficient:

- **BM25** catches exact terms, identifiers, and proper nouns that vectors miss
- **Vectors** capture semantic meaning that keywords can't express

The hybrid merge formula:

```
finalScore = 0.6 × vectorScore + 0.4 × bm25Score
```

This ratio was benchmarked and consistently outperformed other weightings.

### Configuration

| Parameter | Value | Rationale |
|-----------|-------|-----------|
| Vector weight | 0.6 | Semantic matching is slightly more valuable than exact matching |
| BM25 weight | 0.4 | Keyword matching still critical for identifiers and proper nouns |
| Min score | 0.25 | Low enough for tangential hits, high enough to filter noise |
| MMR | Disabled | Negligible benefit on corpora under ~500 files |
| Temporal decay | Disabled | No measurable improvement on small corpora |
| Candidate multiplier | 4× | Retrieve 4× candidates before re-ranking to ensure coverage |

### Index Sources

Index **everything the agent might need**, not just the memory directory:

- `memory/` — daily logs, reference docs, entities
- `TOOLS.md` — tool configurations and capabilities
- `USER.md` — user preferences and context
- `SOUL.md` — agent persona
- `sessions/` — past conversation transcripts

Adding workspace files (TOOLS.md, USER.md, SOUL.md) to the index produced **+87-113% improvement** in recall scores.

## Automated Pipelines

### Daily Extraction Pipeline

Runs after each session or at a daily cron. Finds novel information in session transcripts and extracts durable facts.

```
Session Transcript (JSONL)
    ↓ parse turns, strip metadata
Conversation Text
    ↓ chunk (~400 tokens each)
Text Chunks
    ↓ embed (Qwen3 0.6B, local)
Chunk Embeddings
    ↓ compare against memory corpus embeddings
    ↓ filter: max_similarity < 0.60
Novel Chunks
    ↓ send to Claude Opus
    ↓ extract facts with category prefixes
Extracted Facts → memory/YYYY-MM-DD.md
```

**Key insight:** Embeddings handle SELECTION (fast, free, deterministic). LLM handles UNDERSTANDING (smart, accurate). This is the same hybrid architecture as Mem0 but with flat-file storage.

### Weekly Consolidation Pipeline

Runs weekly. Finds duplicates, merges overlapping memories, promotes high-value entries.

```
Memory Corpus (SQLite)
    ↓ load all chunk embeddings
    ↓ pairwise similarity matrix
    ↓ filter same-file adjacent overlaps
Similarity Pairs
    ↓ greedy cluster (cosine > 0.85)
Duplicate Clusters
    ↓ send to Claude Opus
    ↓ merge, resolve contradictions
Consolidated Entries
    ↓ identify promotion candidates
    ↓ (daily logs not yet in MEMORY.md, sim < 0.70)
Promotions → MEMORY.md
Report → memory/reference/consolidation-YYYY-MM-DD.md
```

### Trigger Schedule

```
Session Start  → extract (background, ~15-30s)
4:30 AM daily  → memory-hygiene (archive, validate, budget)
5:00 AM daily  → memory-extraction (scan sessions → extract facts)
Sunday 7:30 AM → memory-consolidation (cluster → dedup → promote)
```

Every session start triggers extraction from the previous session. Daily and weekly crons are the safety net.

## Why Not...

### Graph Databases (Neo4j, etc.)

For single-user or small-team systems, graph databases add massive infrastructure complexity with minimal benefit. Flat files + hybrid search cover the same ground for <100 entities.

### Multi-stage Retrieval Pipelines

Simple hybrid search (BM25 + vectors) beats complex multi-stage pipelines with rerankers, query expansion, and hypothetical document embeddings — at least until your corpus is large enough to need them.

### Commercial Embedding APIs

Local embedding models (Qwen3 0.6B, Nomic Embed, etc.) are competitive with commercial APIs. Zero API cost, zero latency, zero privacy concerns. Switch to a commercial API only if quality demands it.

### Vector-Only Search

Pure vector search misses exact identifiers, config values, and proper nouns. Always pair with BM25 keyword matching.

## Production Considerations

- **Pre-compaction flush:** Always remind the agent to save durable memories before context compaction discards working memory
- **Daily log size:** Keep under ~3KB. Excess detail should go to `memory/reference/` with a pointer in the daily log
- **Context hygiene:** Use `memory_search` → targeted read instead of loading whole files
- **Embedding model consistency:** Use the same embedding model for indexing and querying
