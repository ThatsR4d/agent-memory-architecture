"""
Daily extraction pipeline.

Scans session transcripts for a given date, finds novel information
not already in the memory corpus, and uses Opus to extract durable facts.

Flow:
1. Find sessions modified on target date
2. Parse turns, concatenate into text
3. Chunk the text (~400 tokens per chunk)
4. Embed each chunk via LM Studio
5. Compare against all existing memory embeddings
6. Keep novel chunks (max similarity < 0.60)
7. Send novel chunks to Opus for fact extraction
8. Write extracted facts to daily log
"""

from datetime import date, datetime
from typing import Optional

from . import config
from .embeddings import embed_texts, max_similarity
from .sessions import load_sessions_for_date, chunk_text
from .store import load_memory_chunks
from .llm import extract_facts
from .writer import append_to_daily_log


def run_extraction(
    target_date: Optional[date] = None,
    dry_run: bool = False,
) -> dict:
    """
    Run the daily extraction pipeline.

    Args:
        target_date: Date to extract from. Defaults to today.
        dry_run: If True, report what would happen without writing.

    Returns:
        Dict with stats: sessions_found, chunks_total, chunks_novel, facts_extracted
    """
    if target_date is None:
        target_date = date.today()

    now = datetime.now().strftime(config.LOG_TIMESTAMP_FMT)
    print(f"\n{'='*60}")
    print(f"  Memory Extraction — {target_date.isoformat()}")
    print(f"  Started: {now}")
    if dry_run:
        print(f"  Mode: DRY RUN")
    print(f"{'='*60}\n")

    stats = {
        "date": target_date.isoformat(),
        "sessions_found": 0,
        "turns_parsed": 0,
        "chunks_total": 0,
        "chunks_novel": 0,
        "facts_extracted": 0,
    }

    # Step 1: Find and parse sessions
    print("Step 1: Loading sessions...")
    sessions = load_sessions_for_date(target_date)
    stats["sessions_found"] = len(sessions)

    if not sessions:
        print(f"  No sessions found for {target_date.isoformat()}")
        print("  Done. Nothing to extract.")
        return stats

    print(f"  Found {len(sessions)} session(s)")

    # Step 2: Extract text and chunk
    print("\nStep 2: Parsing turns and chunking...")
    all_chunks = []
    for session in sessions:
        stats["turns_parsed"] += len(session.turns)
        text = session.full_text
        chunks = chunk_text(text)
        all_chunks.extend(chunks)

    stats["chunks_total"] = len(all_chunks)
    print(f"  {stats['turns_parsed']} turns → {len(all_chunks)} chunks")

    if not all_chunks:
        print("  No chunks to process.")
        return stats

    # Step 3: Embed session chunks
    print("\nStep 3: Embedding session chunks...")
    try:
        chunk_embeddings = embed_texts(all_chunks)
        print(f"  Embedded {len(chunk_embeddings)} chunks")
    except ConnectionError as e:
        print(f"  ✗ {e}")
        print("  Cannot continue without embeddings. Aborting.")
        return stats

    # Step 4: Load existing memory embeddings (memory-only, NOT session transcripts)
    print("\nStep 4: Loading existing memory corpus (memory source only)...")
    memory_chunks = load_memory_chunks(include_embeddings=True)
    corpus_embeddings = [
        c.embedding for c in memory_chunks
        if c.embedding is not None
    ]
    print(f"  {len(memory_chunks)} memory chunks, {len(corpus_embeddings)} with embeddings")

    # Step 5: Filter novel chunks
    print(f"\nStep 5: Finding novel chunks (threshold < {config.NOVELTY_THRESHOLD})...")
    novel_chunks = []
    novel_indices = []

    for i, (chunk, emb) in enumerate(zip(all_chunks, chunk_embeddings)):
        if not corpus_embeddings:
            # No existing memories → everything is novel
            novel_chunks.append(chunk)
            novel_indices.append(i)
            continue

        sim = max_similarity(emb, corpus_embeddings)
        if sim < config.NOVELTY_THRESHOLD:
            novel_chunks.append(chunk)
            novel_indices.append(i)
            if len(novel_chunks) <= 3:  # Log first few
                print(f"  Novel chunk {i}: max_sim={sim:.3f} — {chunk[:80]}...")

    stats["chunks_novel"] = len(novel_chunks)
    novel_pct = (len(novel_chunks) / len(all_chunks) * 100) if all_chunks else 0
    print(f"  {len(novel_chunks)}/{len(all_chunks)} chunks are novel ({novel_pct:.0f}%)")

    if not novel_chunks:
        print("\n  No novel information found. Nothing to extract.")
        return stats

    # Step 6: Extract facts with Opus
    print(f"\nStep 6: Extracting facts with {config.ANTHROPIC_MODEL}...")

    # Concatenate novel chunks for the prompt, with separators
    chunks_for_prompt = "\n\n---\n\n".join(novel_chunks)

    # Limit total prompt size to avoid excessive token usage
    max_prompt_chars = 30000  # ~7500 tokens of conversation text
    if len(chunks_for_prompt) > max_prompt_chars:
        print(f"  Truncating {len(chunks_for_prompt)} chars to {max_prompt_chars}")
        chunks_for_prompt = chunks_for_prompt[:max_prompt_chars]

    if dry_run:
        print(f"  [DRY RUN] Would send {len(novel_chunks)} chunks ({len(chunks_for_prompt)} chars) to Opus")
        print(f"\n  Sample novel chunks:")
        for chunk in novel_chunks[:3]:
            print(f"    • {chunk[:120]}...")
        return stats

    facts = extract_facts(chunks_for_prompt)

    if not facts:
        print("  ✗ No facts extracted (LLM returned empty)")
        return stats

    # Count extracted facts (lines starting with "- ")
    fact_lines = [l for l in facts.splitlines() if l.strip().startswith("- [")]
    stats["facts_extracted"] = len(fact_lines)
    print(f"  Extracted {len(fact_lines)} facts")

    # Step 7: Write to daily log
    print(f"\nStep 7: Writing to daily log...")
    append_to_daily_log(facts, target_date, dry_run=dry_run)

    # Summary
    print(f"\n{'='*60}")
    print(f"  Extraction complete!")
    print(f"  Sessions: {stats['sessions_found']}")
    print(f"  Chunks: {stats['chunks_total']} total, {stats['chunks_novel']} novel")
    print(f"  Facts: {stats['facts_extracted']} extracted")
    print(f"{'='*60}\n")

    return stats
