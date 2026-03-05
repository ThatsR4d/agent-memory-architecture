# CLAUDE.md — Example Project Memory

## Memory System

- **Daily logs:** `memory/YYYY-MM-DD.md` — raw facts, decisions, observations
- **Long-term:** `MEMORY.md` — curated pointers and key facts (this is always loaded)
- **Reference:** `memory/reference/` — detailed docs loaded on demand
- **Search first:** Always use `memory_search` before reading full files

## Memory Rules

1. Write durable facts to `memory/YYYY-MM-DD.md` during the session
2. Before context compaction, flush any unsaved memories to disk
3. Keep daily logs under ~3KB — excess detail goes to `memory/reference/`
4. Never rely on "mental notes" — if it's not written to a file, it doesn't survive restarts

## Memory Search

Use `memory_search` with natural language queries. The system uses hybrid BM25 + vector search:

```
memory_search("deployment configuration")  → searches all indexed files
memory_get("memory/2026-03-01.md")          → reads a specific file
```

## Project Conventions

- Use TypeScript for all new code
- Tests go in `__tests__/` directories
- Deploy via `netlify deploy --prod`
- PR titles follow conventional commits

## Architecture Decisions

- Flat-file memory over databases (74% LoCoMo benchmark with files alone)
- Hybrid search with 0.6 vector / 0.4 BM25 weighting
- Local embeddings via Qwen3 0.6B (zero API cost)
- Automated extraction pipeline extracts facts from session transcripts daily
