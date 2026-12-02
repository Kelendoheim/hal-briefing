#!/usr/bin/env python3
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

WORKSPACE = Path('/root/hermes-workspace')
TOOL_ROOT = WORKSPACE / 'tools' / 'youtube-transcripts'
SITE_CANDIDATES = [
    TOOL_ROOT / 'site-packages',
    TOOL_ROOT / '.venv' / 'lib' / f'python{sys.version_info.major}.{sys.version_info.minor}' / 'site-packages',
    TOOL_ROOT / '.venv' / 'lib64' / f'python{sys.version_info.major}.{sys.version_info.minor}' / 'site-packages',
]
for candidate in SITE_CANDIDATES:
    if candidate.exists():
        sys.path.insert(0, str(candidate))

try:
    from youtube_transcript_api import YouTubeTranscriptApi
except Exception:
    YouTubeTranscriptApi = None

VENV_BIN = TOOL_ROOT / '.venv' / 'bin'
YT_DLP = VENV_BIN / 'yt-dlp'


def extract_video_id(url: str) -> str | None:
    parsed = urlparse(url)
    if parsed.netloc in {'youtu.be', 'www.youtu.be'}:
        vid = parsed.path.strip('/').split('/')[0]
        return vid or None
    if 'youtube.com' in parsed.netloc:
        query_id = parse_qs(parsed.query).get('v', [None])[0]
        if query_id:
            return query_id
        parts = [p for p in parsed.path.split('/') if p]
        if len(parts) >= 2 and parts[0] in {'shorts', 'embed', 'live'}:
            return parts[1]
    match = re.search(r'(?:v=|/)([A-Za-z0-9_-]{11})(?:[?&/#]|$)', url)
    return match.group(1) if match else None


def ytdlp_metadata(url: str) -> dict:
    if not YT_DLP.exists():
        return {}
    try:
        result = subprocess.run(
            [str(YT_DLP), '--dump-single-json', '--skip-download', '--no-warnings', url],
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
        )
    except Exception as exc:
        return {'errors': [f'yt-dlp exception: {exc}']}
    if result.returncode != 0:
        err = (result.stderr or result.stdout or '').strip()
        return {'errors': [err or f'yt-dlp exited {result.returncode}']}
    try:
        data = json.loads(result.stdout)
    except Exception as exc:
        return {'errors': [f'yt-dlp json parse failed: {exc}']}
    return {
        'title': data.get('title'),
        'channel': data.get('channel') or data.get('uploader'),
        'description': data.get('description'),
        'duration_human': data.get('duration_string'),
        'thumbnail': data.get('thumbnail'),
    }


def transcript_payload(video_id: str) -> dict:
    if not video_id or YouTubeTranscriptApi is None:
        return {'ok': False, 'errors': ['youtube_transcript_api unavailable']}
    try:
        api = YouTubeTranscriptApi()
        fetched = api.fetch(video_id, languages=['en'])
        snippets = []
        generated = False
        language = None
        try:
            generated = bool(getattr(fetched, 'is_generated', False))
            language = getattr(fetched, 'language', None)
        except Exception:
            pass
        for snippet in fetched:
            text = getattr(snippet, 'text', None)
            if text:
                snippets.append(text)
        return {
            'ok': True,
            'transcript': '\n'.join(snippets),
            'transcript_source': 'youtube_transcript_api',
            'transcript_is_auto_generated': generated,
            'language': language,
            'errors': [],
        }
    except Exception as exc:
        text = str(exc)
        return {
            'ok': False,
            'errors': [text],
            'transcript_panel_hint': 'transcript' in text.lower() or 'disabled' in text.lower(),
        }


def main() -> int:
    if len(sys.argv) < 2:
        print(json.dumps({'ok': False, 'errors': ['missing url']}))
        return 1
    url = sys.argv[1]
    video_id = extract_video_id(url)
    meta = ytdlp_metadata(url)
    payload = {
        'url': url,
        'video_id': video_id,
        'title': meta.get('title'),
        'channel': meta.get('channel'),
        'description': meta.get('description'),
        'duration_human': meta.get('duration_human'),
        'thumbnail': meta.get('thumbnail'),
        'ok': False,
        'transcript': None,
        'transcript_source': None,
        'transcript_is_auto_generated': None,
        'errors': list(meta.get('errors', [])) if isinstance(meta.get('errors'), list) else [],
        'transcript_panel_hint': False,
    }
    transcript = transcript_payload(video_id) if video_id else {'ok': False, 'errors': ['unable to extract video id']}
    payload['ok'] = bool(transcript.get('ok'))
    payload['transcript'] = transcript.get('transcript')
    payload['transcript_source'] = transcript.get('transcript_source')
    payload['transcript_is_auto_generated'] = transcript.get('transcript_is_auto_generated')
    payload['transcript_panel_hint'] = bool(transcript.get('transcript_panel_hint'))
    payload['errors'].extend(transcript.get('errors', []))
    payload['errors'] = [e for e in payload['errors'] if e]
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
