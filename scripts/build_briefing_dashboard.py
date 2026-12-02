#!/usr/bin/env python3
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

UTC = timezone.utc
WORKSPACE = Path('/root/hermes-workspace')
BRIEFINGS = WORKSPACE / 'briefings'
SITE = WORKSPACE / 'dashboard' / 'site'
DATA = SITE / 'data'
BRIEFING_ARCHIVE = DATA / 'briefings'


def load_json(path: Path) -> dict:
    return json.loads(path.read_text())


def pick(items: list[dict], *, min_score: float = 0.0, limit: int = 10, topic: str | None = None) -> list[dict]:
    out = []
    for item in items:
        if item.get('score', 0) < min_score:
            continue
        if topic and item.get('topic') != topic:
            continue
        out.append(item)
    out.sort(key=lambda x: (x.get('score', 0), x.get('published') or ''), reverse=True)
    return out[:limit]


def main() -> int:
    DATA.mkdir(parents=True, exist_ok=True)
    BRIEFING_ARCHIVE.mkdir(parents=True, exist_ok=True)

    latest = load_json(BRIEFINGS / 'daily-briefing-latest.json')
    news_items = latest.get('news_items', [])
    video_items = latest.get('video_items', [])
    discovery_items = latest.get('discovery_items', [])
    radar_items = latest.get('radar_items', [])
    notes = latest.get('notes', [])
    generated_at = latest.get('generated_at')
    dt = datetime.fromisoformat(generated_at)
    day_key = dt.astimezone(UTC).strftime('%Y-%m-%d')

    top_news = pick(news_items, min_score=6.5, limit=8)
    must_read = pick(news_items, min_score=8.0, limit=6)
    security = pick(news_items, min_score=6.2, limit=6, topic='security')
    ai = pick(news_items, min_score=6.2, limit=6, topic='ai')
    mixed = pick(news_items, min_score=6.2, limit=4, topic='mixed')
    videos = pick(video_items, min_score=6.0, limit=8)
    beyond_feeds = pick(discovery_items, min_score=0.0, limit=6)
    repo_radar = pick(radar_items, min_score=0.0, limit=6)

    topic_counts = Counter(item.get('topic', 'unknown') for item in news_items)
    source_counts = Counter(item.get('source', 'unknown') for item in news_items + video_items)
    avg_news_score = round(sum(item.get('score', 0) for item in news_items) / max(1, len(news_items)), 2)
    avg_video_score = round(sum(item.get('score', 0) for item in video_items) / max(1, len(video_items)), 2)

    payload = {
        'meta': {
            'title': 'HAL // Signal Matrix',
            'generated_at': generated_at,
            'window_start': latest.get('window_start'),
            'window_end': latest.get('window_end'),
            'day_key': day_key,
            'tagline': 'Cybernetic news digestion for Dane',
        },
        'stats': {
            'news_reviewed': len(news_items),
            'videos_reviewed': len(video_items),
            'must_read_count': len(must_read),
            'watchworthy_count': len([v for v in videos if v.get('score', 0) >= 6.5]),
            'avg_news_score': avg_news_score,
            'avg_video_score': avg_video_score,
            'discovery_count': len(beyond_feeds),
            'repo_radar_count': len(repo_radar),
        },
        'sections': {
            'must_read': must_read,
            'top_news': top_news,
            'beyond_feeds': beyond_feeds,
            'repo_radar': repo_radar,
            'security': security,
            'ai': ai,
            'mixed': mixed,
            'videos': videos,
        },
        'topic_counts': dict(topic_counts),
        'source_counts': dict(source_counts.most_common(12)),
        'notes': notes,
        'hero': {
            'headline': top_news[0]['title'] if top_news else 'Low-noise day in the signal matrix',
            'dek': top_news[0]['summary'] if top_news else 'Nothing cracked the upper threat/interest band today.',
            'url': top_news[0]['url'] if top_news else '',
            'score': top_news[0]['score'] if top_news else 0,
        },
    }

    history_index_path = DATA / 'history.json'
    if history_index_path.exists():
        history = json.loads(history_index_path.read_text())
    else:
        history = {'entries': []}

    history_entry = {
        'day_key': day_key,
        'generated_at': generated_at,
        'headline': payload['hero']['headline'],
        'score': payload['hero']['score'],
        'news_reviewed': payload['stats']['news_reviewed'],
        'videos_reviewed': payload['stats']['videos_reviewed'],
        'must_read_count': payload['stats']['must_read_count'],
        'watchworthy_count': payload['stats']['watchworthy_count'],
        'archive': f'data/briefings/{day_key}.json',
    }

    entries = [e for e in history.get('entries', []) if e.get('day_key') != day_key]
    entries.append(history_entry)
    entries.sort(key=lambda e: e.get('day_key', ''), reverse=True)
    history = {'entries': entries[:30]}

    latest_path = DATA / 'latest.json'
    archive_path = BRIEFING_ARCHIVE / f'{day_key}.json'
    latest_path.write_text(json.dumps(payload, indent=2) + '\n')
    archive_path.write_text(json.dumps(payload, indent=2) + '\n')
    history_index_path.write_text(json.dumps(history, indent=2) + '\n')

    print(latest_path)
    print(archive_path)
    print(history_index_path)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
