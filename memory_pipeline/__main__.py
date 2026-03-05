"""
CLI entry point for the memory pipeline.

Usage:
    python -m memory_pipeline extract [--date YYYY-MM-DD] [--dry-run]
    python -m memory_pipeline consolidate [--apply] [--dry-run]
    python -m memory_pipeline status
"""

import argparse
import sys
from datetime import date, datetime

from . import __version__


def cmd_extract(args):
    """Run the daily extraction pipeline."""
    from .extraction import run_extraction

    target_date = None
    if args.date:
        try:
            target_date = date.fromisoformat(args.date)
        except ValueError:
            print(f"✗ Invalid date format: {args.date} (expected YYYY-MM-DD)")
            sys.exit(1)

    stats = run_extraction(target_date=target_date, dry_run=args.dry_run)
    return stats


def cmd_consolidate(args):
    """Run the weekly consolidation pipeline."""
    from .consolidation import run_consolidation

    stats = run_consolidation(apply=args.apply, dry_run=args.dry_run)
    return stats


def cmd_status(args):
    """Print memory corpus stats."""
    from .store import get_corpus_stats, load_memory_chunks
    from .embeddings import pairwise_similarity_matrix
    from .sessions import find_sessions_for_date
    from . import config

    now = datetime.now().strftime(config.LOG_TIMESTAMP_FMT)
    print(f"\n{'='*60}")
    print(f"  Memory Pipeline Status")
    print(f"  Version: {__version__}")
    print(f"  Time: {now}")
    print(f"{'='*60}\n")

    # Corpus stats from SQLite
    print("── Corpus Stats ──")
    try:
        stats = get_corpus_stats()
        print(f"  Total files indexed:    {stats['total_files']}")
        print(f"  Total chunks:           {stats['total_chunks']}")
        print(f"  Chunks with embeddings: {stats['chunks_with_embeddings']}")
        print(f"  Embedding cache:        {stats['embedding_cache_entries']}")
    except FileNotFoundError:
        print("  ✗ Memory database not found")
        return

    # Path breakdown
    print(f"\n── Path Breakdown ──")
    paths = stats["distinct_paths"]
    categories = {"MEMORY.md": 0, "memory/": 0, "memory/archive/": 0, "memory/reference/": 0, "other": 0}
    for p in paths:
        if p == "MEMORY.md":
            categories["MEMORY.md"] += 1
        elif p.startswith("memory/reference/"):
            categories["memory/reference/"] += 1
        elif p.startswith("memory/archive/"):
            categories["memory/archive/"] += 1
        elif p.startswith("memory/"):
            categories["memory/"] += 1
        else:
            categories["other"] += 1
    for cat, count in categories.items():
        if count > 0:
            print(f"  {cat}: {count} files")

    # Today's sessions
    print(f"\n── Today's Sessions ──")
    today_sessions = find_sessions_for_date()
    print(f"  Sessions modified today: {len(today_sessions)}")
    for s in today_sessions:
        size_kb = s.stat().st_size / 1024
        print(f"    {s.name} ({size_kb:.1f} KB)")

    # Duplicate detection (quick scan — memory chunks only, not sessions)
    print(f"\n── Duplicate Detection (quick scan, memory only) ──")
    try:
        chunks = load_memory_chunks(include_embeddings=True)
        embedded = [c for c in chunks if c.embedding is not None]
        print(f"  Scanning {len(embedded)} memory chunks...")

        if len(embedded) > 1:
            embeddings = [c.embedding for c in embedded]
            raw_pairs = pairwise_similarity_matrix(embeddings)
            
            # Filter out same-file adjacent chunk overlaps
            pairs = []
            for i, j, s in raw_pairs:
                ci, cj = embedded[i], embedded[j]
                if ci.path == cj.path and ci.start_line <= cj.end_line and cj.start_line <= ci.end_line:
                    continue
                pairs.append((i, j, s))
            
            dup_pairs = [(i, j, s) for i, j, s in pairs if s >= config.DUPLICATE_THRESHOLD]
            high_pairs = [(i, j, s) for i, j, s in pairs if s >= 0.90]
            print(f"  Cross-file/non-adjacent pairs above {config.DUPLICATE_THRESHOLD}: {len(dup_pairs)}")
            print(f"  Cross-file/non-adjacent pairs above 0.90:  {len(high_pairs)}")

            if dup_pairs[:5]:
                print(f"\n  Top duplicates (cross-file):")
                for i, j, s in dup_pairs[:5]:
                    print(f"    sim={s:.3f}: `{embedded[i].path}` ↔ `{embedded[j].path}`")
        else:
            print(f"  Not enough embedded chunks for comparison")

    except Exception as e:
        print(f"  ⚠ Could not run duplicate scan: {e}")

    # Last extraction/consolidation
    print(f"\n── Recent Pipeline Runs ──")
    _show_recent_runs()

    print()


def _show_recent_runs():
    """Show timestamps of recent extraction and consolidation runs."""
    from . import config
    import re

    # Check daily logs for Auto-Extracted sections
    memory_dir = config.MEMORY_DIR
    if memory_dir.exists():
        extraction_dates = []
        for f in sorted(memory_dir.iterdir(), reverse=True):
            if f.is_file() and f.suffix == ".md":
                try:
                    content = f.read_text(encoding="utf-8")
                    if "## Auto-Extracted" in content or "### Extraction at" in content:
                        extraction_dates.append(f.stem)
                except:
                    pass
            if len(extraction_dates) >= 3:
                break

        if extraction_dates:
            print(f"  Last extractions: {', '.join(extraction_dates)}")
        else:
            print(f"  No previous extractions found")

    # Check reference dir for consolidation reports
    ref_dir = config.REFERENCE_DIR
    if ref_dir.exists():
        consol_dates = []
        for f in sorted(ref_dir.iterdir(), reverse=True):
            if f.name.startswith("consolidation-") and f.suffix == ".md":
                consol_dates.append(f.stem.replace("consolidation-", ""))
            if len(consol_dates) >= 3:
                break

        if consol_dates:
            print(f"  Last consolidations: {', '.join(consol_dates)}")
        else:
            print(f"  No previous consolidations found")


def main():
    parser = argparse.ArgumentParser(
        prog="memory_pipeline",
        description="Automated memory extraction and consolidation for OpenClaw.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    subparsers = parser.add_subparsers(dest="command", help="Pipeline command")

    # Extract command
    extract_parser = subparsers.add_parser(
        "extract",
        help="Daily extraction: scan sessions → find novel info → extract facts",
    )
    extract_parser.add_argument(
        "--date",
        type=str,
        default=None,
        help="Target date (YYYY-MM-DD). Defaults to today.",
    )
    extract_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would happen without writing anything.",
    )

    # Consolidate command
    consolidate_parser = subparsers.add_parser(
        "consolidate",
        help="Weekly consolidation: cluster → deduplicate → promote",
    )
    consolidate_parser.add_argument(
        "--apply",
        action="store_true",
        help="Auto-apply safe changes (promote to MEMORY.md).",
    )
    consolidate_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would happen without writing anything.",
    )

    # Status command
    subparsers.add_parser(
        "status",
        help="Show memory corpus statistics.",
    )

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(1)

    if args.command == "extract":
        cmd_extract(args)
    elif args.command == "consolidate":
        cmd_consolidate(args)
    elif args.command == "status":
        cmd_status(args)


if __name__ == "__main__":
    main()
