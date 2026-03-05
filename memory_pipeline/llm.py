"""
Anthropic LLM integration for fact extraction and consolidation.

Uses Claude Opus 4.6 for understanding tasks:
- Extracting durable facts from novel conversation chunks
- Consolidating and deduplicating memory clusters
"""

import os
from typing import Optional

from . import config

# ── Prompt templates ───────────────────────────────────────────────────────────

EXTRACTION_PROMPT = """You are a memory extraction system. Given conversation excerpts that contain NEW information not already in the agent's memory, extract durable facts worth remembering.

Extract ONLY:
- Decisions made (e.g., "chose X over Y because Z")
- Preferences stated (e.g., "prefers dark mode", "uses Opus for quality tasks")
- Facts learned (e.g., "project X deployed to netlify site Y")
- Action items or commitments
- Technical configurations or settings changed
- Key names, IDs, URLs, or identifiers mentioned

Do NOT extract:
- Transient conversation flow ("let me check that", "sounds good")
- Information that's only relevant in the moment
- Duplicates of what's already known

Output as a markdown list, one fact per line, with a brief category prefix:
- [decision] Chose Qwen3 0.6B over Nomic Embed for memory search
- [preference] Uses Opus 4.6 for quality-critical tasks
- [fact] Project dashboard deployed to Netlify site abc123
- [config] Memory search vectorWeight set to 0.6

Conversation excerpts:
{chunks}"""

CONSOLIDATION_PROMPT = """You are a memory consolidation system. You're given clusters of related memory entries that contain overlapping or duplicate information.

For each cluster:
1. Identify the core fact(s) they all describe
2. Keep the most comprehensive and up-to-date version
3. If entries contradict each other, prefer the NEWER one (dates are in the entry paths)
4. Write a single consolidated entry that captures everything important

Also identify any entries that should be PROMOTED to the long-term memory file (MEMORY.md) because they contain durable, frequently-relevant information.

Output format:
## Cluster 1: [topic]
**Keep**: [the consolidated entry text]
**Remove/Archive**: [paths of redundant entries]
**Promote to MEMORY.md**: [yes/no + the entry text if yes]

Clusters:
{clusters}"""


def _get_api_key() -> str:
    """
    Get the Anthropic API key. Checks (in order):
    1. ANTHROPIC_API_KEY environment variable
    2. OpenClaw's auth-profiles.json (anthropic:manual profile)
    """
    # Check env first
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        return key

    # Fall back to OpenClaw's auth store
    import json
    auth_path = config.AUTH_PROFILES
    if auth_path.exists():
        try:
            with open(auth_path) as f:
                data = json.load(f)
            profile = data.get("profiles", {}).get(config.AUTH_PROFILE_NAME, {})
            token = profile.get("token")
            if token:
                return token
        except (json.JSONDecodeError, KeyError):
            pass

    raise EnvironmentError(
        "Anthropic API key not found. Set ANTHROPIC_API_KEY env var "
        f"or ensure {config.AUTH_PROFILES} has a valid '{config.AUTH_PROFILE_NAME}' profile."
    )


def _get_client():
    """Get Anthropic client with API key from env or OpenClaw auth store."""
    try:
        import anthropic
    except ImportError:
        raise ImportError(
            "anthropic package not installed. Run: pip install anthropic>=0.42.0"
        )

    return anthropic.Anthropic(api_key=_get_api_key())


def _call_llm(prompt: str, max_retries: int = None) -> str:
    """
    Send a prompt to Opus and return the response text.

    Retries once on failure by default. Returns empty string on total failure.
    """
    if max_retries is None:
        max_retries = config.LLM_RETRY_COUNT

    client = _get_client()

    for attempt in range(max_retries + 1):
        try:
            response = client.messages.create(
                model=config.ANTHROPIC_MODEL,
                max_tokens=config.LLM_MAX_TOKENS,
                messages=[{"role": "user", "content": prompt}],
            )
            # Extract text from response
            text_blocks = [
                block.text
                for block in response.content
                if hasattr(block, "text")
            ]
            return "\n".join(text_blocks)

        except Exception as e:
            if attempt < max_retries:
                print(f"  ⚠ LLM call failed (attempt {attempt + 1}), retrying: {e}")
            else:
                print(f"  ✗ LLM call failed after {max_retries + 1} attempts: {e}")
                return ""

    return ""


def extract_facts(chunks_text: str) -> str:
    """
    Send novel conversation chunks to Opus for fact extraction.

    Args:
        chunks_text: Concatenated text of novel chunks to analyze.

    Returns:
        Markdown-formatted list of extracted facts, or empty string on failure.
    """
    prompt = EXTRACTION_PROMPT.format(chunks=chunks_text)
    return _call_llm(prompt)


def consolidate_clusters(clusters_text: str) -> str:
    """
    Send memory clusters to Opus for consolidation and deduplication.

    Args:
        clusters_text: Formatted text describing clusters and their entries.

    Returns:
        Opus's consolidation analysis, or empty string on failure.
    """
    prompt = CONSOLIDATION_PROMPT.format(clusters=clusters_text)
    return _call_llm(prompt)
