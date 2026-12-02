#!/usr/bin/env python3
"""
First-pass planning scaffold for a daily news briefing.

This script does not yet perform the full crawl. It exists to capture the
planned source categories, scoring model, and next implementation steps so the
pipeline can be upgraded incrementally.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timezone
import json
from pathlib import Path


@dataclass
class Source:
    kind: str
    name: str
    priority: str
    notes: str


NEWS_SOURCES = [
    Source("community", "Hacker News", "high", "Front page + relevant new posts in last 24h"),
    Source("community", "Reddit security/AI subreddits", "high", "Use accessible JSON/RSS endpoints where possible"),
    Source("news", "Cybersecurity news sites", "high", "Prefer reputable reporting and research blogs"),
    Source("news", "AI news sites", "high", "Prefer primary sources and technical reporting"),
]

VIDEO_SOURCES = [
    Source("youtube", "David Bombal", "high", "Cybersecurity / networking / interviews"),
    Source("youtube", "John Hammond", "high", "Security analysis / walkthroughs"),
    Source("youtube", "NahamSec", "high", "Bug bounty / security content"),
    Source("youtube", "NetworkChuck", "medium", "Broad IT / security / hype-check needed"),
    Source("youtube", "Fireship", "high", "Fast developer / AI / platform updates"),
]

SCORING = {
    "news": {
        "impact": 0.30,
        "novelty": 0.20,
        "credibility": 0.20,
        "relevance": 0.20,
        "actionability": 0.10,
    },
    "video": {
        "creator_trust": 0.20,
        "substance": 0.25,
        "novelty": 0.20,
        "technical_depth": 0.20,
        "time_to_value": 0.15,
    },
}


def main() -> None:
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "scaffold-only",
        "schedule": {
            "time": "10:00",
            "timezone": "America/New_York",
            "cadence": "daily",
        },
        "sources": {
            "news": [asdict(s) for s in NEWS_SOURCES],
            "videos": [asdict(s) for s in VIDEO_SOURCES],
        },
        "scoring": SCORING,
        "next_steps": [
            "Add fetchers for HN, Reddit, RSS/news sources, and YouTube feeds",
            "Add transcript retrieval for supported YouTube videos",
            "Rank and dedupe items from the previous 24 hours",
            "Emit final Telegram-friendly briefing markdown",
        ],
    }

    out = Path("/root/hermes-workspace/briefings/daily-news-briefing-plan.json")
    out.write_text(json.dumps(payload, indent=2) + "\n")
    print(out)


if __name__ == "__main__":
    main()
