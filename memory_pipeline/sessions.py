"""
Session JSONL parser.

Reads OpenClaw session transcripts from ~/.openclaw/agents/main/sessions/*.jsonl
and extracts user/assistant message text, stripping metadata wrappers.
"""

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, date
from pathlib import Path
from typing import Optional

from . import config


@dataclass
class SessionTurn:
    """A single turn (message) in a session conversation."""
    role: str          # "user" or "assistant"
    text: str          # The actual message text
    timestamp: str     # ISO timestamp

    def __repr__(self) -> str:
        preview = self.text[:80] + "..." if len(self.text) > 80 else self.text
        return f"SessionTurn(role={self.role!r}, text={preview!r})"


@dataclass
class Session:
    """A parsed session with its turns."""
    id: str
    file_path: Path
    timestamp: str
    turns: list[SessionTurn]

    @property
    def full_text(self) -> str:
        """Concatenate all turns into a single text block."""
        parts = []
        for turn in self.turns:
            prefix = "USER:" if turn.role == "user" else "ASSISTANT:"
            parts.append(f"{prefix} {turn.text}")
        return "\n\n".join(parts)


# ── Metadata stripping ─────────────────────────────────────────────────────────

# Pattern to match the metadata blocks that OpenClaw prepends to user messages
_METADATA_PATTERN = re.compile(
    r'^(?:'
    r'(?:Conversation info \(untrusted metadata\):\s*```json\s*\{[^}]*\}\s*```\s*)'
    r'|(?:Sender \(untrusted metadata\):\s*```json\s*\{[^}]*\}\s*```\s*)'
    r'|(?:\[.*?\]\s*\[Subagent (?:Context|Task)\].*?\n\n)'  # Subagent headers
    r')+',
    re.DOTALL | re.MULTILINE
)

# Also match timestamp + context headers like "[Thu 2026-03-05 00:40 MST]"
_TIMESTAMP_HEADER = re.compile(
    r'^\[(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}\s+\w+\]\s*',
    re.MULTILINE
)


def strip_metadata(text: str) -> str:
    """
    Strip OpenClaw metadata wrappers from user message text.

    Removes:
    - Conversation info JSON blocks
    - Sender info JSON blocks
    - Subagent context headers
    - Leading timestamp headers
    - System instruction blocks (session startup)
    """
    # Remove metadata blocks
    cleaned = _METADATA_PATTERN.sub('', text).strip()

    # Remove leading timestamp headers
    cleaned = _TIMESTAMP_HEADER.sub('', cleaned).strip()

    # Skip system instruction messages (session startup, etc.)
    if cleaned.startswith("A new session was started via"):
        return ""

    return cleaned


def _extract_text(content) -> str:
    """Extract text from message content (handles string or array of blocks)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
        return " ".join(parts)
    return ""


# ── Session parsing ────────────────────────────────────────────────────────────

def parse_session_file(filepath: Path) -> Optional[Session]:
    """
    Parse a single session JSONL file into a Session object.

    Skips non-message lines (thinking_level_change, model_change, etc.).
    Strips metadata from user messages.
    Only includes turns with non-empty text.
    """
    turns = []
    session_id = ""
    session_ts = ""

    try:
        with open(filepath, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue

                line_type = obj.get("type")

                if line_type == "session":
                    session_id = obj.get("id", "")
                    session_ts = obj.get("timestamp", "")

                elif line_type == "message":
                    msg = obj.get("message", {})
                    role = msg.get("role", "")

                    # Only keep user and assistant messages
                    if role not in ("user", "assistant"):
                        continue

                    raw_text = _extract_text(msg.get("content", ""))

                    if role == "user":
                        text = strip_metadata(raw_text)
                    else:
                        text = raw_text

                    # Skip very short turns (one-word acks, filler)
                    stripped = text.strip()
                    if stripped and len(stripped) >= 20:
                        turns.append(SessionTurn(
                            role=role,
                            text=stripped,
                            timestamp=obj.get("timestamp", ""),
                        ))

    except (OSError, IOError) as e:
        print(f"  ⚠ Could not read {filepath}: {e}")
        return None

    if not turns:
        return None

    return Session(
        id=session_id,
        file_path=filepath,
        timestamp=session_ts,
        turns=turns,
    )


MIN_SESSION_SIZE_BYTES = 5000  # Skip tiny probe/test files (< 5KB)


def find_sessions_for_date(target_date: Optional[date] = None) -> list[Path]:
    """
    Find session JSONL files modified on the given date.

    If target_date is None, uses today.
    Skips probe/test sessions under 5KB and backup/deleted/reset files.
    Returns list of file paths sorted by modification time.
    """
    if target_date is None:
        target_date = date.today()

    sessions_dir = config.SESSIONS_DIR
    if not sessions_dir.exists():
        return []

    matching = []
    for f in sessions_dir.iterdir():
        # Only match active .jsonl files (not .lock, .bak, .reset.*, .deleted.*)
        if not f.name.endswith(".jsonl"):
            continue
        if ".jsonl." in f.name:  # catches .jsonl.lock, .jsonl.bak, etc.
            continue
        # Skip tiny probe/test sessions
        size = f.stat().st_size
        if size < MIN_SESSION_SIZE_BYTES:
            continue
        # Check if file was modified on target date
        mtime = datetime.fromtimestamp(f.stat().st_mtime).date()
        if mtime == target_date:
            matching.append(f)

    matching.sort(key=lambda p: p.stat().st_mtime)
    return matching


def load_sessions_for_date(target_date: Optional[date] = None) -> list[Session]:
    """
    Load and parse all sessions from a given date.

    Returns list of Session objects with non-empty turns.
    """
    files = find_sessions_for_date(target_date)
    sessions = []

    for f in files:
        session = parse_session_file(f)
        if session and session.turns:
            sessions.append(session)

    return sessions


def chunk_text(text: str) -> list[str]:
    """
    Split text into overlapping chunks of ~CHUNK_SIZE_CHARS with CHUNK_OVERLAP_CHARS overlap.

    Returns list of text chunks. Empty chunks are filtered out.
    """
    if not text:
        return []

    size = config.CHUNK_SIZE_CHARS
    overlap = config.CHUNK_OVERLAP_CHARS
    step = size - overlap

    if len(text) <= size:
        return [text]

    chunks = []
    start = 0
    while start < len(text):
        end = start + size
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        start += step

    return chunks
