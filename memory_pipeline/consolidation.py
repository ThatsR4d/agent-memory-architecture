"""
Weekly consolidation pipeline.

Clusters related memories, deduplicates, identifies promotion candidates,
and generates a consolidation report.

Flow:
1. Load all memory embeddings from SQLite
2. Build pairwise similarity matrix
3. Find duplicate clusters (similarity > 0.85)
4. Identify promotion candidates from daily logs
5. Send clusters to Opus for consolidation analysis
6. Generate report and optionally auto-apply safe changes
"""

from datetime import date, datetime
from typing import Optional

from . import config
from .embeddings import pairwise_similarity_matrix, max_similarity
from .store import load_memory_chunks, MemoryChunk
from .llm import consolidate_clusters
from .writer import write_consolidation_report, append_to_memory_md


def _greedy_cluster(
    pairs: list[tuple[int, int, float]],
    n: int,
    threshold: float,
) -> list[list[int]]:
    """
    Greedy clustering from sorted similarity pairs.

    Takes the highest-similarity pair, creates/merges clusters,
    continues until no more pairs above threshold.

    Returns list of clusters, each cluster being a list of indices.
    """
    # Map each index to its cluster id
    cluster_map: dict[int, int] = {}
    clusters: dict[int, list[int]] = {}
    next_cluster_id = 0

    for i, j, sim in pairs:
        if sim < threshold:
            break  # Pairs are sorted desc, so we can stop

        ci = cluster_map.get(i)
        cj = cluster_map.get(j)

        if ci is None and cj is None:
            # New cluster
            cid = next_cluster_id
            next_cluster_id += 1
            clusters[cid] = [i, j]
            cluster_map[i] = cid
            cluster_map[j] = cid
        elif ci is not None and cj is None:
            # Add j to i's cluster
            clusters[ci].append(j)
            cluster_map[j] = ci
        elif ci is None and cj is not None:
            # Add i to j's cluster
            clusters[cj].append(i)
            cluster_map[i] = cj
        elif ci != cj:
            # Merge clusters
            # Move all from cj into ci
            for idx in clusters[cj]:
                cluster_map[idx] = ci
            clusters[ci].extend(clusters[cj])
            del clusters[cj]
        # else: ci == cj, already in same cluster

    return [sorted(set(indices)) for indices in clusters.values()]


def _format_cluster_for_llm(
    cluster_indices: list[int],
    chunks: list[MemoryChunk],
    cluster_num: int,
) -> str:
    """Format a cluster of chunks for the consolidation LLM prompt."""
    lines = [f"### Cluster {cluster_num}"]
    for idx in cluster_indices:
        c = chunks[idx]
        lines.append(f"\n**Source**: `{c.path}` (lines {c.start_line}-{c.end_line})")
        lines.append(f"**Text**: {c.text}")
    return "\n".join(lines)


def _find_promotion_candidates(
    chunks: list[MemoryChunk],
    duplicate_cluster_indices: set[int],
) -> list[MemoryChunk]:
    """
    Find daily log chunks that are NOT already similar to MEMORY.md
    and could be promoted.

    Uses the chunks' own embeddings to check against MEMORY.md chunks.
    """
    memory_md_embeddings = [
        c.embedding for c in chunks
        if c.is_memory_md and c.embedding is not None
    ]

    candidates = []
    for i, chunk in enumerate(chunks):
        # Only daily log chunks
        if not chunk.is_daily_log:
            continue
        # Skip chunks without embeddings
        if chunk.embedding is None:
            continue
        # Skip chunks already in duplicate clusters (they'll be consolidated)
        if i in duplicate_cluster_indices:
            continue

        # Check if already similar to MEMORY.md
        if memory_md_embeddings:
            sim = max_similarity(chunk.embedding, memory_md_embeddings)
            if sim >= config.PROMOTION_THRESHOLD:
                continue  # Already captured in MEMORY.md

        candidates.append(chunk)

    return candidates


def run_consolidation(
    apply: bool = False,
    dry_run: bool = False,
) -> dict:
    """
    Run the weekly consolidation pipeline.

    Args:
        apply: If True, auto-apply safe changes (promote to MEMORY.md).
        dry_run: If True, report what would happen without writing anything.

    Returns:
        Dict with stats.
    """
    today = date.today()
    now = datetime.now().strftime(config.LOG_TIMESTAMP_FMT)
    print(f"\n{'='*60}")
    print(f"  Memory Consolidation — {today.isoformat()}")
    print(f"  Started: {now}")
    if dry_run:
        print(f"  Mode: DRY RUN")
    elif apply:
        print(f"  Mode: AUTO-APPLY enabled")
    else:
        print(f"  Mode: REPORT ONLY (use --apply to auto-apply)")
    print(f"{'='*60}\n")

    stats = {
        "date": today.isoformat(),
        "total_chunks": 0,
        "chunks_with_embeddings": 0,
        "duplicate_clusters": 0,
        "total_duplicates": 0,
        "promotion_candidates": 0,
        "applied": apply and not dry_run,
    }

    # Step 1: Load memory-only embeddings (exclude session transcripts)
    print("Step 1: Loading memory corpus (memory source only)...")
    all_chunks = load_memory_chunks(include_embeddings=True)
    stats["total_chunks"] = len(all_chunks)

    # Filter to chunks that have embeddings
    embedded_chunks = [c for c in all_chunks if c.embedding is not None]
    stats["chunks_with_embeddings"] = len(embedded_chunks)
    print(f"  {len(all_chunks)} total chunks, {len(embedded_chunks)} with embeddings")

    if len(embedded_chunks) < 2:
        print("  Not enough chunks with embeddings for clustering.")
        return stats

    # Step 2: Build similarity matrix
    print("\nStep 2: Computing pairwise similarities...")
    embeddings = [c.embedding for c in embedded_chunks]
    raw_pairs = pairwise_similarity_matrix(embeddings)

    # Filter out same-file adjacent chunks (chunking overlap artifacts)
    pairs = []
    skipped_adjacent = 0
    for i, j, s in raw_pairs:
        ci, cj = embedded_chunks[i], embedded_chunks[j]
        if ci.path == cj.path:
            # Skip if chunks overlap in line range (adjacent from same file)
            if (ci.start_line <= cj.end_line and cj.start_line <= ci.end_line):
                skipped_adjacent += 1
                continue
        pairs.append((i, j, s))

    # Count high-similarity pairs
    dup_pairs = [(i, j, s) for i, j, s in pairs if s >= config.DUPLICATE_THRESHOLD]
    print(f"  {len(raw_pairs)} raw pairs, {skipped_adjacent} same-file overlaps filtered")
    print(f"  {len(dup_pairs)} cross-file or non-adjacent duplicates above {config.DUPLICATE_THRESHOLD}")

    # Step 3: Find duplicate clusters
    print(f"\nStep 3: Clustering duplicates...")
    clusters = _greedy_cluster(pairs, len(embedded_chunks), config.DUPLICATE_THRESHOLD)
    stats["duplicate_clusters"] = len(clusters)

    all_clustered_indices = set()
    for cl in clusters:
        all_clustered_indices.update(cl)
    stats["total_duplicates"] = len(all_clustered_indices)

    print(f"  Found {len(clusters)} duplicate clusters containing {len(all_clustered_indices)} chunks")

    if clusters:
        for i, cl in enumerate(clusters[:5]):  # Show first 5
            paths = set(embedded_chunks[idx].path for idx in cl)
            print(f"  Cluster {i+1}: {len(cl)} chunks from {paths}")

    # Step 4: Find promotion candidates
    print(f"\nStep 4: Finding promotion candidates...")
    candidates = _find_promotion_candidates(embedded_chunks, all_clustered_indices)
    stats["promotion_candidates"] = len(candidates)
    print(f"  {len(candidates)} daily log chunks are promotion candidates")

    if candidates:
        for c in candidates[:5]:  # Show first 5
            print(f"  → {c.path}: {c.text[:80]}...")

    # Step 5: Build consolidation prompt for Opus (if we have clusters)
    report_parts = []
    consolidation_result = ""

    if clusters and not dry_run:
        print(f"\nStep 5: Sending {len(clusters)} clusters to {config.ANTHROPIC_MODEL}...")

        cluster_texts = []
        for i, cl_indices in enumerate(clusters):
            ct = _format_cluster_for_llm(cl_indices, embedded_chunks, i + 1)
            cluster_texts.append(ct)

        # Limit to avoid excessive prompt size
        combined = "\n\n".join(cluster_texts)
        if len(combined) > 30000:
            print(f"  Truncating from {len(combined)} to 30000 chars")
            combined = combined[:30000]

        consolidation_result = consolidate_clusters(combined)

        if consolidation_result:
            print(f"  Received consolidation analysis ({len(consolidation_result)} chars)")
            report_parts.append("## Consolidation Analysis\n\n" + consolidation_result)
        else:
            print(f"  ⚠ LLM returned empty response")
    elif clusters and dry_run:
        print(f"\nStep 5: [DRY RUN] Would send {len(clusters)} clusters to Opus")
    else:
        print(f"\nStep 5: No duplicate clusters to consolidate")

    # Step 6: Build report
    print(f"\nStep 6: Generating report...")
    report_lines = [
        f"## Summary",
        f"- Total chunks in corpus: {stats['total_chunks']}",
        f"- Chunks with embeddings: {stats['chunks_with_embeddings']}",
        f"- Duplicate clusters found: {stats['duplicate_clusters']}",
        f"- Total chunks in clusters: {stats['total_duplicates']}",
        f"- Promotion candidates: {stats['promotion_candidates']}",
        f"- Auto-apply: {'Yes' if stats['applied'] else 'No'}",
        "",
    ]

    if clusters:
        report_lines.append("## Duplicate Clusters\n")
        for i, cl_indices in enumerate(clusters):
            report_lines.append(f"### Cluster {i+1} ({len(cl_indices)} chunks)")
            for idx in cl_indices:
                c = embedded_chunks[idx]
                report_lines.append(f"- `{c.path}` L{c.start_line}-{c.end_line}: {c.text[:100]}...")
            report_lines.append("")

    if candidates:
        report_lines.append("## Promotion Candidates\n")
        for c in candidates:
            report_lines.append(f"- `{c.path}` L{c.start_line}-{c.end_line}: {c.text[:100]}...")
        report_lines.append("")

    if report_parts:
        report_lines.extend(report_parts)

    full_report = "\n".join(report_lines)

    # Write report (always, unless dry_run)
    write_consolidation_report(full_report, dry_run=dry_run)

    # Step 7: Auto-apply if enabled
    if apply and not dry_run and consolidation_result:
        print(f"\nStep 7: Auto-applying safe changes...")

        # Extract promotion recommendations from LLM output
        # Look for "Promote to MEMORY.md: yes" followed by content
        import re
        promote_blocks = re.findall(
            r'\*\*Promote to MEMORY\.md\*\*:\s*[Yy]es\s*[-–—]?\s*(.*?)(?=\n##|\n\*\*|\Z)',
            consolidation_result,
            re.DOTALL,
        )
        if promote_blocks:
            promoted_text = "\n".join(f"- {block.strip()}" for block in promote_blocks if block.strip())
            if promoted_text:
                append_to_memory_md(promoted_text, dry_run=False)
                print(f"  Promoted {len(promote_blocks)} entries to MEMORY.md")
        else:
            print(f"  No entries flagged for promotion")
    elif apply and dry_run:
        print(f"\nStep 7: [DRY RUN] Would auto-apply promotions")
    else:
        print(f"\nStep 7: Skipping auto-apply (not enabled)")

    # Final summary
    print(f"\n{'='*60}")
    print(f"  Consolidation complete!")
    print(f"  Clusters: {stats['duplicate_clusters']}")
    print(f"  Duplicates: {stats['total_duplicates']}")
    print(f"  Promotion candidates: {stats['promotion_candidates']}")
    print(f"{'='*60}\n")

    return stats
