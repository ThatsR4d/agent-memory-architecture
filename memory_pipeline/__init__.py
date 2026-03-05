"""
Memory Pipeline — Automated memory extraction and consolidation for OpenClaw.

Two pipelines:
1. Daily extraction: Scan session transcripts → find novel info → extract durable facts
2. Weekly consolidation: Cluster memories → deduplicate → promote → clean up corpus

Architecture: Hybrid embedding (Qwen3 0.6B via LM Studio) + LLM (Opus 4.6 via Anthropic).
"""

__version__ = "0.1.0"
__author__ = "Vanessa / OpenClaw"
