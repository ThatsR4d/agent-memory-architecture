"""
Read-only access to OpenClaw's SQLite memory store.

Loads chunks with their embeddings and metadata from ~/.openclaw/memory/main.sqlite.
NEVER writes to this database — OpenClaw manages it.
"""

import sqlite3
from dataclasses import dataclass, field
from typing import Optional

from . import config
from .embeddings import parse_embedding


@dataclass
class MemoryChunk:
    """A chunk of text from the memory store with its embedding and metadata."""
    id: str
    path: str
    source: str
    start_line: int
    end_line: int
    text: str
    embedding: Optional[list[float]] = field(default=None, repr=False)
    updated_at: int = 0

    @property
    def is_daily_log(self) -> bool:
        """Whether this chunk is from a daily memory log (memory/YYYY-MM-DD*.md)."""
        return self.path.startswith("memory/") and not self.path.startswith("memory/reference/") and not self.path.startswith("memory/archive/")

    @property
    def is_memory_md(self) -> bool:
        """Whether this chunk is from MEMORY.md."""
        return self.path == "MEMORY.md"

    @property
    def is_reference(self) -> bool:
        """Whether this chunk is from the reference directory."""
        return self.path.startswith("memory/reference/")


def get_connection() -> sqlite3.Connection:
    """Open a read-only connection to the memory SQLite database."""
    db_path = config.SQLITE_DB
    if not db_path.exists():
        raise FileNotFoundError(f"Memory database not found at {db_path}")
    # Open in read-only mode via URI
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def load_all_chunks(include_embeddings: bool = True, source_filter: str | None = None) -> list[MemoryChunk]:
    """
    Load chunks from the memory store.

    Args:
        include_embeddings: If True, parse and include embedding vectors.
            Set to False for faster loading when embeddings aren't needed.
        source_filter: If set, only return chunks with this source value.
            Use "memory" to exclude session transcript chunks.
    """
    conn = get_connection()
    try:
        base_cols = "id, path, source, start_line, end_line, text, updated_at"
        emb_cols = "id, path, source, start_line, end_line, text, embedding, updated_at"
        cols = emb_cols if include_embeddings else base_cols

        if source_filter:
            rows = conn.execute(
                f"SELECT {cols} FROM chunks WHERE source = ?", (source_filter,)
            ).fetchall()
        else:
            rows = conn.execute(f"SELECT {cols} FROM chunks").fetchall()

        chunks = []
        for row in rows:
            embedding = None
            if include_embeddings:
                embedding = parse_embedding(row["embedding"])

            chunks.append(MemoryChunk(
                id=row["id"],
                path=row["path"],
                source=row["source"],
                start_line=row["start_line"],
                end_line=row["end_line"],
                text=row["text"],
                embedding=embedding,
                updated_at=row["updated_at"],
            ))
        return chunks
    finally:
        conn.close()


def load_memory_chunks(include_embeddings: bool = True) -> list[MemoryChunk]:
    """
    Load only memory-source chunks (excludes session transcripts).
    
    This is the correct function for novelty detection and consolidation —
    session chunks are ephemeral transcripts, not durable memory entries.
    """
    return load_all_chunks(include_embeddings=include_embeddings, source_filter="memory")


def load_chunks_by_path(path_prefix: str, include_embeddings: bool = True) -> list[MemoryChunk]:
    """Load chunks whose path starts with a given prefix."""
    conn = get_connection()
    try:
        if include_embeddings:
            rows = conn.execute(
                "SELECT id, path, source, start_line, end_line, text, embedding, updated_at "
                "FROM chunks WHERE path LIKE ?",
                (path_prefix + "%",),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, path, source, start_line, end_line, text, updated_at "
                "FROM chunks WHERE path LIKE ?",
                (path_prefix + "%",),
            ).fetchall()

        chunks = []
        for row in rows:
            embedding = None
            if include_embeddings:
                embedding = parse_embedding(row["embedding"])
            chunks.append(MemoryChunk(
                id=row["id"],
                path=row["path"],
                source=row["source"],
                start_line=row["start_line"],
                end_line=row["end_line"],
                text=row["text"],
                embedding=embedding,
                updated_at=row["updated_at"],
            ))
        return chunks
    finally:
        conn.close()


def get_corpus_stats() -> dict:
    """Get summary statistics about the memory corpus."""
    conn = get_connection()
    try:
        chunk_count = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        file_count = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        cache_count = conn.execute("SELECT COUNT(*) FROM embedding_cache").fetchone()[0]

        # Count chunks with embeddings
        embedded_count = conn.execute(
            "SELECT COUNT(*) FROM chunks WHERE embedding IS NOT NULL AND embedding != ''"
        ).fetchone()[0]

        # Distinct paths
        paths = conn.execute("SELECT DISTINCT path FROM chunks ORDER BY path").fetchall()
        path_list = [r[0] for r in paths]

        return {
            "total_chunks": chunk_count,
            "total_files": file_count,
            "embedding_cache_entries": cache_count,
            "chunks_with_embeddings": embedded_count,
            "distinct_paths": path_list,
        }
    finally:
        conn.close()
