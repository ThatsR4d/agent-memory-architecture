# Memory Hierarchy Template

Use this structure as a starting point for any LLM agent memory system.

## Directory Structure

```
workspace/
├── MEMORY.md                    # Always loaded — curated pointers, key facts
├── USER.md                      # User preferences, communication style
├── TOOLS.md                     # Available tools, API endpoints, credentials
├── SOUL.md                      # Agent persona, behavior guidelines
│
├── memory/
│   ├── 2026-03-01.md            # Daily log — facts, decisions, observations
│   ├── 2026-03-02.md
│   ├── 2026-03-03.md
│   │
│   ├── reference/               # Detailed docs loaded on demand
│   │   ├── project-alpha.md     # Project-specific deep context
│   │   ├── deployment-guide.md  # How-to reference
│   │   └── model-benchmarks.md  # Technical reference data
│   │
│   ├── entities/                # One file per key entity (optional)
│   │   ├── project-alpha.md
│   │   ├── person-alice.md
│   │   └── service-api-v2.md
│   │
│   └── archive/                 # Old daily logs (auto-archived)
│       ├── 2026-01-15.md
│       └── 2026-02-01.md
│
└── sessions/                    # Session transcripts (auto-generated)
    ├── session-abc123.jsonl
    └── session-def456.jsonl
```

## MEMORY.md Template

```markdown
# MEMORY.md — Long-Term Memory

## Active Projects
- Project Alpha: [status] — see memory/reference/project-alpha.md
- Project Beta: [status] — deployed to [URL]

## Key Decisions
- Chose [tool X] over [tool Y] because [reason] (2026-03-01)
- Architecture: flat-file memory with hybrid search (2026-02-15)

## User Preferences
- Prefers concise responses with code examples
- Uses [IDE/editor] for development
- Timezone: [timezone]

## Important References
- API docs: memory/reference/api-docs.md
- Deploy guide: memory/reference/deployment-guide.md
```

## Daily Log Template

```markdown
# Memory Log — 2026-03-05

## Session Notes
- Discussed [topic] — decided to [decision]
- Fixed [bug] in [component] — root cause was [cause]

## Decisions
- [decision]: Chose X over Y because Z

## Facts Learned
- [fact]: Project Alpha uses PostgreSQL 16
- [config]: API rate limit is 100 req/min

## TODO
- [ ] Follow up on [task]
- [ ] Review [PR/doc]
```

## Loading Strategy

| Content | When to Load | How |
|---------|-------------|-----|
| MEMORY.md | Always (session start) | Inject into system prompt |
| USER.md | Always (session start) | Inject into system prompt |
| Today's daily log | Always (session start) | Auto-load |
| Yesterday's daily log | Always (session start) | Auto-load |
| Reference docs | On demand | Via memory_search query |
| Entity files | On demand | Via memory_search query |
| Old daily logs | On demand | Via memory_search query |
| Session transcripts | On demand | Via memory_search query |

## Write Patterns

- **During session:** Append facts to `memory/YYYY-MM-DD.md`
- **Before compaction:** Flush any unsaved memories to disk
- **When detail grows:** Move excess content to `memory/reference/` with pointer in daily log
- **Periodically:** Run consolidation to deduplicate and promote durable entries to MEMORY.md
