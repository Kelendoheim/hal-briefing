#!/usr/bin/env python3
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable
from urllib.parse import parse_qs, quote_plus, unquote, urlparse

import requests

UTC = timezone.utc
NOW = datetime.now(UTC)
SINCE = NOW - timedelta(hours=24)
WORKSPACE = Path('/root/hermes-workspace')
OUT_DIR = WORKSPACE / 'briefings'
OUT_DIR.mkdir(parents=True, exist_ok=True)
YOUTUBE_TRANSCRIPT_HELPER = WORKSPACE / 'scripts' / 'fetch_youtube_transcript.py'

HEADERS = {
    'User-Agent': 'HelpfulHAL-NewsBriefing/0.2 (+Hermes)',
    'Accept': 'application/json, text/xml, application/xml, text/html;q=0.8, */*;q=0.5',
}
TIMEOUT = 12
MAX_ITEMS_PER_SOURCE = 12
MAX_NEWS = 12
MAX_VIDEOS = 8
DDG_RESULTS_PER_QUERY = 5
DDG_MAX_DISCOVERY_ITEMS = 4
MAX_RUNTIME_SECONDS = 180
MIN_SECONDS_FOR_DDG = 35
MIN_SECONDS_FOR_VIDEO_ENRICH = 25
HN_IDS_PER_FEED = 10
HN_METADATA_FETCH_LIMIT = 6
VIDEO_ENRICH_LIMIT = 2
GITHUB_RADAR_FILE = OUT_DIR / 'github-radar-repos.json'
START_MONO = time.monotonic()
DEADLINE_MONO = START_MONO + MAX_RUNTIME_SECONDS

CYBER_KEYWORDS = {
    'security','cyber','cybersecurity','ransomware','malware','phishing','vulnerability',
    'cve','exploit','zero-day','zeroday','breach','threat','apt','infosec','forensics',
    'botnet','xss','sqli','supply chain','password','authentication','iam','oauth'
}
AI_KEYWORDS = {
    'ai','artificial intelligence','llm','gpt','model','agent','inference','openai',
    'anthropic','gemini','claude','mistral','deepseek','ollama','embedding','rag',
    'fine-tuning','finetuning','reasoning','transformer'
}
VIDEO_SEEDS = {
    'David Bombal': ['david bombal'],
    'John Hammond': ['john hammond'],
    'NahamSec': ['nahamsec'],
    'NetworkChuck': ['networkchuck', 'network chuck'],
    'Fireship': ['fireship'],
}

DEFAULT_GITHUB_RADAR_REPOS = [
    {'repo': 'NousResearch/hermes-agent', 'label': 'Hermes Agent'},
    {'repo': 'modelcontextprotocol/servers', 'label': 'MCP Servers'},
    {'repo': 'simonw/llm', 'label': 'Simon Willison LLM'},
    {'repo': 'microsoft/playwright', 'label': 'Playwright'},
]

DISCOVERY_TRUSTED_DOMAINS = {
    'arstechnica.com',
    'bleepingcomputer.com',
    'blog.google',
    'cloud.google.com',
    'cyberscoop.com',
    'cyfirma.com',
    'deepmind.google',
    'github.com',
    'huggingface.co',
    'krebsonsecurity.com',
    'microsoft.com',
    'openai.com',
    'anthropic.com',
    'securityweek.com',
    'simonwillison.net',
    'techcrunch.com',
    'thehackernews.com',
    'theverge.com',
    'wired.com',
}

RSS_SOURCES = [
    ('The Hacker News', 'https://feeds.feedburner.com/TheHackersNews'),
    ('Krebs on Security', 'https://krebsonsecurity.com/feed/'),
    ('BleepingComputer', 'https://www.bleepingcomputer.com/feed/'),
    ('Dark Reading', 'https://www.darkreading.com/rss.xml'),
    ('Schneier on Security', 'https://www.schneier.com/blog/atom.xml'),
    ('Google Security Blog', 'https://security.googleblog.com/atom.xml'),
    ('OpenAI Blog', 'https://openai.com/news/rss.xml'),
    ('Anthropic News', 'https://www.anthropic.com/news/rss.xml'),
    ('Google AI Blog', 'https://blog.google/technology/ai/rss/'),
    ('Simon Willison', 'https://simonwillison.net/atom/everything/'),
    ('AI News', 'https://buttondown.com/ainews/rss'),
]

REDDIT_FEEDS = [
    ('r/cybersecurity', 'https://www.reddit.com/r/cybersecurity/new/.rss'),
    ('r/netsec', 'https://www.reddit.com/r/netsec/new/.rss'),
    ('r/MachineLearning', 'https://www.reddit.com/r/MachineLearning/new/.rss'),
    ('r/LocalLLaMA', 'https://www.reddit.com/r/LocalLLaMA/new/.rss'),
    ('r/artificial', 'https://www.reddit.com/r/artificial/new/.rss'),
]

HN_ENDPOINTS = [
    ('Hacker News Top', 'https://hacker-news.firebaseio.com/v0/topstories.json'),
    ('Hacker News New', 'https://hacker-news.firebaseio.com/v0/newstories.json'),
]
YOUTUBE_RSS = [
    ('David Bombal', 'https://www.youtube.com/feeds/videos.xml?channel_id=UC0ArlFuFYMpEewyRBzdLHiw'),
    ('John Hammond', 'https://www.youtube.com/feeds/videos.xml?channel_id=UCVeW9qkBjo3zosnqUbG7CFw'),
    ('NahamSec', 'https://www.youtube.com/feeds/videos.xml?channel_id=UCCZDt7MuC3Hzs6IH4xODLBw'),
    ('NetworkChuck', 'https://www.youtube.com/feeds/videos.xml?channel_id=UC9x0AN7BWHpCDHSm9NiJFJQ'),
    ('Fireship', 'https://www.youtube.com/feeds/videos.xml?channel_id=UCsBjURrPoezykLs9EqgamOA'),
]


@dataclass
class Item:
    kind: str
    source: str
    title: str
    url: str
    published: str | None
    summary: str
    score: float
    rationale: list[str]
    topic: str
    creator: str | None = None
    confidence: str = 'medium'
    worth_watching: str | None = None
    duration_human: str | None = None
    transcript_available: bool = False
    transcript_source: str | None = None
    discovered_via: str | None = None
    repo: str | None = None


class PageMetadataParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_title = False
        self.title_parts: list[str] = []
        self.meta: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or '').strip() for k, v in attrs}
        if tag.lower() == 'title':
            self.in_title = True
            return
        if tag.lower() == 'meta':
            key = (attr_map.get('property') or attr_map.get('name') or attr_map.get('itemprop') or '').lower()
            content = attr_map.get('content', '')
            if key and content and key not in self.meta:
                self.meta[key] = content
            return
        if tag.lower() == 'time':
            dt = attr_map.get('datetime')
            if dt and 'time:datetime' not in self.meta:
                self.meta['time:datetime'] = dt

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == 'title':
            self.in_title = False

    def handle_data(self, data: str) -> None:
        if self.in_title and len(''.join(self.title_parts)) < 400:
            self.title_parts.append(data)

    @property
    def title(self) -> str:
        return clean_html(''.join(self.title_parts))


def http_get(url: str, *, params=None) -> requests.Response | None:
    remaining = seconds_left()
    if remaining <= 1.0:
        return None
    try:
        r = requests.get(url, headers=HEADERS, timeout=min(TIMEOUT, max(2.0, remaining)), params=params)
        if r.status_code == 200:
            return r
        return None
    except Exception:
        return None


def seconds_left() -> float:
    return DEADLINE_MONO - time.monotonic()


def budget_ok(*, reserve: float = 0.0) -> bool:
    return seconds_left() > reserve


def clean_html(text: str) -> str:
    text = re.sub(r'<[^>]+>', ' ', text or '')
    text = re.sub(r'\s+', ' ', text)
    return text.strip()


def parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except Exception:
        pass
    for fmt in ('%Y-%m-%dT%H:%M:%S%z', '%Y-%m-%dT%H:%M:%S.%f%z', '%Y-%m-%dT%H:%M:%SZ'):
        try:
            dt = datetime.strptime(value, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            return dt.astimezone(UTC)
        except Exception:
            continue
    return None


def recent_enough(dt: datetime | None) -> bool:
    return dt is None or dt >= SINCE


def infer_topic(text: str) -> str:
    lower = text.lower()
    cyber_hits = sum(1 for k in CYBER_KEYWORDS if k in lower)
    ai_hits = sum(1 for k in AI_KEYWORDS if k in lower)
    if cyber_hits > ai_hits:
        return 'security'
    if ai_hits > cyber_hits:
        return 'ai'
    return 'mixed'


def summarize(text: str, limit: int = 380) -> str:
    text = clean_html(text)
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(' ', 1)[0].strip()
    return cut + '…'


def normalized_title(title: str) -> str:
    return re.sub(r'[^a-z0-9]+', ' ', (title or '').lower()).strip()


STOPWORDS = {
    'a', 'an', 'and', 'are', 'as', 'at', 'be', 'for', 'from', 'gives', 'how',
    'in', 'into', 'is', 'it', 'its', 'new', 'of', 'on', 'or', 'says', 'show',
    'that', 'the', 'their', 'this', 'to', 'up', 'was', 'with', 'won', 'you',
}


def title_tokens(title: str) -> set[str]:
    words = normalized_title(title).split()
    return {word for word in words if len(word) >= 4 and word not in STOPWORDS and not word.isdigit()}


def title_similarity(left: str, right: str) -> float:
    left_tokens = title_tokens(left)
    right_tokens = title_tokens(right)
    if not left_tokens or not right_tokens:
        return 0.0
    overlap = len(left_tokens & right_tokens)
    return max(
        overlap / max(len(left_tokens), len(right_tokens)),
        overlap / min(len(left_tokens), len(right_tokens)),
    )


def domain_from_url(url: str) -> str:
    try:
        return (urlparse(url).netloc or '').lower().removeprefix('www.')
    except Exception:
        return ''


def display_source_from_url(url: str) -> str:
    domain = domain_from_url(url)
    if not domain:
        return 'Unknown source'
    return domain


def is_trusted_discovery_domain(domain: str) -> bool:
    if not domain:
        return False
    if domain in DISCOVERY_TRUSTED_DOMAINS:
        return True
    return any(domain.endswith(f'.{root}') for root in DISCOVERY_TRUSTED_DOMAINS)


def ddg_discovery_queries() -> list[tuple[str, str]]:
    month_hint = NOW.strftime('%B %Y')
    return [
        ('Cybersecurity', f'cybersecurity breach exploit CVE ransomware {month_hint}'),
        ('AI', f'AI model release agent open source {month_hint}'),
    ]


def unique_preserve(values: Iterable[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        cleaned = value.strip()
        key = cleaned.lower()
        if not cleaned or key in seen:
            continue
        out.append(cleaned)
        seen.add(key)
    return out


def is_generic_youtube_description(text: str | None) -> bool:
    if not text:
        return True
    lower = clean_html(text).lower()
    generic_prefixes = [
        'enjoy the videos and music you love',
        'share your videos with friends, family, and the world',
        'about press copyright contact us creators advertise developers',
    ]
    return any(prefix in lower for prefix in generic_prefixes)


def transcript_excerpt(text: str, limit: int = 340) -> str:
    chunks: list[str] = []
    seen: set[str] = set()
    total = 0
    for raw in text.splitlines():
        cleaned = clean_html(raw)
        if not cleaned:
            continue
        if cleaned.lower() in {'[music]', '[applause]', '[laughter]'}:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        if total + len(cleaned) + (1 if chunks else 0) > limit:
            break
        chunks.append(cleaned)
        seen.add(key)
        total += len(cleaned)
    return ' '.join(chunks)


def extract_ddg_result_url(href: str) -> str:
    raw = (href or '').strip()
    if not raw:
        return ''
    if raw.startswith('//'):
        raw = 'https:' + raw
    try:
        parsed = urlparse(raw)
        query = parse_qs(parsed.query)
        if 'uddg' in query and query['uddg']:
            return unquote(query['uddg'][0])
    except Exception:
        pass
    return raw


def parse_ddg_lite_results(html_text: str) -> list[dict[str, str]]:
    pattern = re.compile(
        r'<a[^>]+href="(?P<href>[^"]+)"[^>]*class=["\']result-link["\']>(?P<title>.*?)</a>.*?'
        r'(?:<td class=["\']result-snippet["\']>\s*(?P<snippet>.*?)\s*</td>).*?'
        r'<span class=["\']link-text["\']>(?P<link_text>.*?)</span>',
        re.IGNORECASE | re.DOTALL,
    )
    results: list[dict[str, str]] = []
    for match in pattern.finditer(html_text or ''):
        title = clean_html(match.group('title') or '')
        snippet = summarize(match.group('snippet') or '', limit=320)
        link_text = clean_html(match.group('link_text') or '')
        href = extract_ddg_result_url(match.group('href') or '')
        if not title or not href:
            continue
        if 'sponsored' in title.lower() or 'sponsored' in snippet.lower():
            continue
        results.append({
            'title': title,
            'snippet': snippet,
            'display_url': link_text,
            'url': href,
        })
    return results


def fetch_page_metadata(url: str) -> dict[str, str | None]:
    response = http_get(url)
    if not response:
        return {'title': None, 'description': None, 'published': None, 'site_name': None}
    content_type = (response.headers.get('content-type') or '').lower()
    if 'html' not in content_type and 'xml' not in content_type and not response.text:
        return {'title': None, 'description': None, 'published': None, 'site_name': None}

    parser = PageMetadataParser()
    try:
        parser.feed(response.text[:200000])
    except Exception:
        pass

    published = (
        parser.meta.get('article:published_time')
        or parser.meta.get('og:published_time')
        or parser.meta.get('publish-date')
        or parser.meta.get('parsely-pub-date')
        or parser.meta.get('pubdate')
        or parser.meta.get('datepublished')
        or parser.meta.get('time:datetime')
    )
    description = (
        parser.meta.get('og:description')
        or parser.meta.get('description')
        or parser.meta.get('twitter:description')
    )
    title = parser.meta.get('og:title') or parser.meta.get('twitter:title') or parser.title
    site_name = parser.meta.get('og:site_name')
    return {
        'title': clean_html(title or '') or None,
        'description': summarize(description or '', limit=320) if description else None,
        'published': published,
        'site_name': clean_html(site_name or '') or None,
    }


def fetch_ddg_discovery_items() -> tuple[list[Item], Counter]:
    stats: Counter = Counter()
    discovered: list[Item] = []
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()

    for lane, query in ddg_discovery_queries():
        if not budget_ok(reserve=MIN_SECONDS_FOR_DDG):
            stats['budget_skips'] += 1
            break
        response = http_get('https://lite.duckduckgo.com/lite/', params={'q': query, 'kl': 'us-en'})
        if not response:
            stats['query_failures'] += 1
            continue

        stats['queries_run'] += 1
        raw_results = parse_ddg_lite_results(response.text)
        stats['raw_results'] += len(raw_results)

        for result in raw_results[:DDG_RESULTS_PER_QUERY]:
            if not budget_ok(reserve=MIN_SECONDS_FOR_DDG):
                stats['budget_skips'] += 1
                break
            url = result['url']
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)

            metadata = fetch_page_metadata(url)
            title = metadata.get('title') or result['title']
            key = normalized_title(title or '')
            if not key or key in seen_titles:
                continue
            seen_titles.add(key)

            published_dt = parse_dt(metadata.get('published'))
            if published_dt and published_dt < SINCE - timedelta(hours=12):
                stats['skipped_old_results'] += 1
                continue

            summary = metadata.get('description') or result['snippet'] or result['display_url']
            source = metadata.get('site_name') or display_source_from_url(url)
            score, rationale, topic = score_news(title or '', summary or '', source or 'Unknown source', url)
            rationale = unique_preserve(rationale + ['surfaced by broader DDG search', f'{lane.lower()} discovery lane'])

            domain = domain_from_url(url)
            trusted_domain = is_trusted_discovery_domain(domain)
            if trusted_domain:
                score = min(10.0, round(score + 0.4, 1))
                rationale = unique_preserve(rationale + ['source appears reputable'])
            else:
                score = max(0.0, round(score - 1.2, 1))
                rationale = unique_preserve(rationale + ['source credibility less certain'])

            if not trusted_domain and not published_dt:
                stats['skipped_low_trust_results'] += 1
                continue
            if score < 6.0:
                stats['skipped_low_score_results'] += 1
                continue

            item = Item(
                kind='news',
                source=source or 'Unknown source',
                title=title or result['title'],
                url=url,
                published=published_dt.isoformat() if published_dt else None,
                summary=summary or result['display_url'],
                score=score,
                rationale=rationale[:4],
                topic=topic,
                confidence='medium-high' if published_dt else 'medium-low',
                discovered_via='ddg',
            )
            discovered.append(item)
            if len(discovered) >= DDG_MAX_DISCOVERY_ITEMS + 2:
                break
            time.sleep(0.15)
        time.sleep(0.25)

    discovered = sort_items(dedupe(discovered))[:DDG_MAX_DISCOVERY_ITEMS]
    stats['unique_discoveries'] = len(discovered)
    return discovered, stats


def merge_discovery_items(news_items: list[Item], discovery_items: list[Item]) -> tuple[list[Item], list[Item], int]:
    merged = list(news_items)
    by_key = {normalized_title(item.title): item for item in merged if normalized_title(item.title)}
    novel: list[Item] = []
    corroborated = 0

    for item in discovery_items:
        key = normalized_title(item.title)
        if not key:
            continue
        existing = by_key.get(key)
        if existing:
            existing.rationale = unique_preserve(existing.rationale + ['corroborated by broader DDG search'])
            existing.score = min(10.0, round(existing.score + 0.3, 1))
            if existing.confidence == 'medium-low':
                existing.confidence = 'medium'
            corroborated += 1
            continue
        item.rationale = unique_preserve(item.rationale + ['not present in subscribed feeds'])
        merged.append(item)
        novel.append(item)
        by_key[key] = item
    return merged, novel, corroborated


def detect_github_mode() -> str:
    if shutil.which('gh'):
        try:
            result = subprocess.run(
                ['gh', 'auth', 'status'],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if result.returncode == 0:
                return 'gh'
        except Exception:
            pass
    return 'public-api'


def github_api_json(endpoint: str, *, mode: str) -> object | None:
    if mode == 'gh':
        try:
            result = subprocess.run(
                ['gh', 'api', endpoint],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if result.returncode == 0 and (result.stdout or '').strip():
                return json.loads(result.stdout)
        except Exception:
            return None

    headers = {
        **HEADERS,
        'Accept': 'application/vnd.github+json',
    }
    token = os.getenv('GITHUB_TOKEN') or os.getenv('GH_TOKEN')
    if token:
        headers['Authorization'] = f'Bearer {token}'
    try:
        remaining = seconds_left()
        if remaining <= 1.0:
            return None
        response = requests.get(
            f'https://api.github.com{endpoint}',
            headers=headers,
            timeout=min(TIMEOUT, max(2.0, remaining)),
        )
        if response.status_code == 200:
            return response.json()
    except Exception:
        return None
    return None


def load_github_radar_repos() -> list[dict[str, str]]:
    if GITHUB_RADAR_FILE.exists():
        try:
            data = json.loads(GITHUB_RADAR_FILE.read_text())
            if isinstance(data, list):
                cleaned = []
                for entry in data:
                    if not isinstance(entry, dict):
                        continue
                    repo = (entry.get('repo') or '').strip()
                    label = (entry.get('label') or repo).strip()
                    if repo:
                        cleaned.append({'repo': repo, 'label': label})
                if cleaned:
                    return cleaned
        except Exception:
            pass
    return list(DEFAULT_GITHUB_RADAR_REPOS)


def score_repo_radar(text: str, repo: str, *, has_release: bool) -> tuple[float, list[str], str]:
    topic = infer_topic(text)
    rationale = []
    score = 5.9

    if has_release:
        score += 0.9
        rationale.append('new release landed in a tracked repo')
    else:
        rationale.append('tracked repo saw fresh activity in the last 24h')

    if repo in {'openclaw/openclaw', 'modelcontextprotocol/servers', 'simonw/llm', 'microsoft/playwright'}:
        score += 0.4
        rationale.append('directly adjacent to your tooling world')

    keyword_hits = sum(1 for k in (CYBER_KEYWORDS | AI_KEYWORDS) if k in text.lower())
    score += min(1.2, keyword_hits * 0.18)
    if keyword_hits >= 3:
        rationale.append('matches AI/security/tooling priorities')

    if any(term in text.lower() for term in ['security', 'cve', 'vulnerability', 'patch', 'fix', 'auth', 'oauth']):
        score += 0.4
        rationale.append('may affect security or reliability work')

    return round(min(10.0, score), 1), rationale[:4], topic


def fetch_github_radar_items() -> tuple[list[Item], str, Counter]:
    mode = detect_github_mode()
    stats: Counter = Counter()
    items: list[Item] = []

    for entry in load_github_radar_repos():
        if not budget_ok(reserve=15):
            stats['budget_skips'] += 1
            break
        repo = entry['repo']
        label = entry.get('label') or repo
        repo_data = github_api_json(f'/repos/{repo}', mode=mode)
        if not isinstance(repo_data, dict):
            stats['repo_failures'] += 1
            continue

        description = clean_html(repo_data.get('description') or '')
        pushed_at = parse_dt(repo_data.get('pushed_at'))
        releases = github_api_json(f'/repos/{repo}/releases?per_page=3', mode=mode)
        release = None
        if isinstance(releases, list):
            for candidate in releases:
                published = parse_dt((candidate or {}).get('published_at') or (candidate or {}).get('created_at'))
                if published and published >= SINCE:
                    release = candidate
                    break

        if release:
            published = parse_dt(release.get('published_at') or release.get('created_at'))
            body = clean_html(release.get('body') or '')
            tag_name = (release.get('tag_name') or '').strip()
            release_title = (release.get('name') or tag_name or 'new release').strip()
            summary = summarize(body or description or f'{label} published a fresh release on GitHub.', limit=320)
            text = f'{label} {description} {release_title} {body}'
            score, rationale, topic = score_repo_radar(text, repo, has_release=True)
            items.append(Item(
                kind='repo',
                source='GitHub Radar',
                title=f'{label} released {release_title}',
                url=release.get('html_url') or f'https://github.com/{repo}/releases',
                published=published.isoformat() if published else None,
                summary=summary,
                score=score,
                rationale=rationale,
                topic=topic,
                confidence='high' if mode == 'gh' else 'medium-high',
                repo=repo,
            ))
            stats['release_hits'] += 1
            time.sleep(0.15)
            continue

        if pushed_at and pushed_at >= SINCE:
            summary = summarize(
                f'{description or label} saw fresh GitHub activity. Latest repo push landed at {pushed_at.strftime("%Y-%m-%d %H:%M UTC")}.',
                limit=320,
            )
            text = f'{label} {description}'
            score, rationale, topic = score_repo_radar(text, repo, has_release=False)
            items.append(Item(
                kind='repo',
                source='GitHub Radar',
                title=f'{label} had fresh repo activity',
                url=repo_data.get('html_url') or f'https://github.com/{repo}',
                published=pushed_at.isoformat(),
                summary=summary,
                score=score,
                rationale=rationale,
                topic=topic,
                confidence='high' if mode == 'gh' else 'medium-high',
                repo=repo,
            ))
            stats['activity_hits'] += 1
        time.sleep(0.15)

    items = sort_items(items)[:5]
    stats['unique_items'] = len(items)
    return items, mode, stats


def fetch_transcript_helper(url: str) -> dict | None:
    if not YOUTUBE_TRANSCRIPT_HELPER.exists():
        return None
    remaining = seconds_left()
    if remaining <= 3.0:
        return None
    try:
        result = subprocess.run(
            ['python3', str(YOUTUBE_TRANSCRIPT_HELPER), url, '--json-only'],
            capture_output=True,
            text=True,
            timeout=min(20, max(3.0, remaining)),
            check=False,
        )
    except Exception:
        return None

    stdout = (result.stdout or '').strip()
    if not stdout:
        return None

    try:
        return json.loads(stdout.splitlines()[-1])
    except Exception:
        return None


def enrich_video_item(item: Item, stats: Counter) -> Item:
    data = fetch_transcript_helper(item.url)
    if not data:
        stats['helper_unavailable_or_failed'] += 1
        return item

    helper_title = (data.get('title') or '').strip()
    helper_channel = (data.get('channel') or '').strip()
    helper_desc = (data.get('description') or '').strip()
    helper_duration = data.get('duration_human')

    if helper_title:
        item.title = helper_title
    if helper_channel:
        item.source = helper_channel
        item.creator = helper_channel
    if helper_duration:
        item.duration_human = helper_duration
    if helper_desc and not is_generic_youtube_description(helper_desc):
        candidate = summarize(helper_desc)
        if is_generic_youtube_description(item.summary) or len(candidate) > len(item.summary):
            item.summary = candidate

    base_score, base_rationale, base_topic, base_worth = score_video(item.title, item.summary, item.creator or item.source or 'Unknown')
    item.score = base_score
    item.rationale = unique_preserve(base_rationale + item.rationale)
    item.topic = base_topic
    item.worth_watching = base_worth

    if data.get('ok') and data.get('transcript'):
        excerpt = transcript_excerpt(data['transcript'])
        if excerpt:
            item.summary = summarize(excerpt, limit=340)
        item.transcript_available = True
        item.transcript_source = data.get('transcript_source')
        item.confidence = 'high' if not data.get('transcript_is_auto_generated') else 'medium-high'
        item.score = min(10.0, round(item.score + 0.8, 1))
        item.rationale = unique_preserve(item.rationale + ['direct transcript evidence available'])
        stats['transcripts_retrieved'] += 1
        if item.transcript_source and item.transcript_source.startswith('invidious'):
            stats['alternate_transcript_source_hits'] += 1
        return item

    errors_blob = json.dumps(data.get('errors', []))
    if 'failedprecondition' in errors_blob.lower():
        item.rationale = unique_preserve(item.rationale + ['transcript appears available but YouTube blocked extraction'])
        stats['transcripts_blocked_by_youtube'] += 1
    if data.get('transcript_panel_hint'):
        stats['transcript_panel_hints'] += 1
    item.confidence = 'medium' if data.get('transcript_panel_hint') else 'medium-low'
    return item


def score_news(title: str, summary: str, source: str, url: str) -> tuple[float, list[str], str]:
    text = f'{title} {summary}'.lower()
    rationale = []
    score = 4.8
    topic = infer_topic(text)

    keyword_hits = sum(1 for k in (CYBER_KEYWORDS | AI_KEYWORDS) if k in text)
    score += min(2.2, keyword_hits * 0.18)
    if keyword_hits >= 4:
        rationale.append('dense with relevant cyber/AI signals')

    high_impact_terms = ['zero-day','breach','ransomware','critical','cve','exploit','agent','model','release','launch','incident','supply chain']
    impact_hits = sum(1 for t in high_impact_terms if t in text)
    score += min(1.8, impact_hits * 0.35)
    if impact_hits:
        rationale.append('appears materially consequential')

    trusted_bonus_sources = ['The Hacker News','Krebs on Security','BleepingComputer','Google Security Blog','OpenAI Blog','Anthropic News','Simon Willison','Hacker News Top','Hacker News New']
    if source in trusted_bonus_sources:
        score += 0.7
        rationale.append('source is generally high-signal')

    if 'reddit' in url:
        score -= 0.6
        rationale.append('community signal, lower credibility than primary reporting')

    if len(title.split()) < 4:
        score -= 0.4

    score = max(0.0, min(10.0, score))
    if not rationale:
        rationale.append('relevant but moderate signal')
    return round(score, 1), rationale[:3], topic


def score_video(title: str, summary: str, creator: str) -> tuple[float, list[str], str, str]:
    text = f'{title} {summary}'.lower()
    rationale = []
    score = 5.0
    topic = infer_topic(text)

    if creator in {'John Hammond', 'David Bombal', 'Fireship', 'NahamSec'}:
        score += 1.0
        rationale.append('creator has strong track record')
    elif creator == 'NetworkChuck':
        score += 0.2
        rationale.append('popular creator, but hype-check applied')

    keyword_hits = sum(1 for k in (CYBER_KEYWORDS | AI_KEYWORDS) if k in text)
    score += min(1.6, keyword_hits * 0.16)
    if keyword_hits >= 3:
        rationale.append('topic matches briefing priorities')

    low_value_terms = ['shorts', 'giveaway', 'livestream', 'q&a', 'vlog', 'reaction']
    if any(t in text for t in low_value_terms):
        score -= 1.3
        rationale.append('format likely lower density')

    high_value_terms = ['walkthrough', 'tutorial', 'exploit', 'analysis', 'news', 'deep dive', 'agent', 'security', 'hack', 'ctf']
    if any(t in text for t in high_value_terms):
        score += 0.9
        rationale.append('likely substantive technical content')

    score = max(0.0, min(10.0, score))
    if score >= 8.5:
        worth = 'Definitely worth watching'
    elif score >= 7.0:
        worth = 'Probably worth watching'
    elif score >= 5.5:
        worth = 'Watch only if the topic grabs you'
    else:
        worth = 'Skip unless you are unusually curious'
    return round(score, 1), rationale[:3], topic, worth


def parse_rss(url: str, source_name: str, kind: str) -> list[Item]:
    r = http_get(url)
    if not r:
        return []
    try:
        root = ET.fromstring(r.text)
    except Exception:
        return []

    ns = {
        'atom': 'http://www.w3.org/2005/Atom',
        'media': 'http://search.yahoo.com/mrss/',
        'yt': 'http://www.youtube.com/xml/schemas/2015',
    }
    items: list[Item] = []

    if root.tag.endswith('rss') or root.find('channel') is not None:
        channel = root.find('channel') if root.find('channel') is not None else root
        for entry in channel.findall('item')[:MAX_ITEMS_PER_SOURCE]:
            title = (entry.findtext('title') or '').strip()
            link = (entry.findtext('link') or '').strip()
            pub = entry.findtext('pubDate') or entry.findtext('published') or entry.findtext('updated')
            dt = parse_dt(pub)
            if not recent_enough(dt):
                continue
            desc = entry.findtext('description') or entry.findtext('{http://purl.org/rss/1.0/modules/content/}encoded') or ''
            summary = summarize(desc)
            if kind == 'video':
                score, rationale, topic, worth = score_video(title, summary, source_name)
                items.append(Item(kind='video', source=source_name, title=title, url=link, published=dt.isoformat() if dt else None, summary=summary, score=score, rationale=rationale, topic=topic, creator=source_name, confidence='medium', worth_watching=worth))
            else:
                score, rationale, topic = score_news(title, summary, source_name, link)
                items.append(Item(kind='news', source=source_name, title=title, url=link, published=dt.isoformat() if dt else None, summary=summary, score=score, rationale=rationale, topic=topic))
        return items

    # Atom / YouTube
    for entry in root.findall('atom:entry', ns):
        title = (entry.findtext('atom:title', default='', namespaces=ns) or '').strip()
        link = ''
        for link_el in entry.findall('atom:link', ns):
            href = link_el.attrib.get('href')
            rel = link_el.attrib.get('rel', 'alternate')
            if href and rel == 'alternate':
                link = href
                break
        pub = entry.findtext('atom:published', default='', namespaces=ns) or entry.findtext('atom:updated', default='', namespaces=ns)
        dt = parse_dt(pub)
        if not recent_enough(dt):
            continue
        media_desc = entry.find('media:group/media:description', ns)
        summary_text = entry.findtext('atom:summary', default='', namespaces=ns) or (media_desc.text if media_desc is not None and media_desc.text else '')
        summary = summarize(summary_text)
        if kind == 'video':
            score, rationale, topic, worth = score_video(title, summary, source_name)
            items.append(Item(kind='video', source=source_name, title=title, url=link, published=dt.isoformat() if dt else None, summary=summary, score=score, rationale=rationale, topic=topic, creator=source_name, confidence='medium', worth_watching=worth))
        else:
            score, rationale, topic = score_news(title, summary, source_name, link)
            items.append(Item(kind='news', source=source_name, title=title, url=link, published=dt.isoformat() if dt else None, summary=summary, score=score, rationale=rationale, topic=topic))
    return items[:MAX_ITEMS_PER_SOURCE]


def fetch_hn() -> list[Item]:
    out: list[Item] = []
    seen_ids = set()
    metadata_fetches = 0
    for source_name, endpoint in HN_ENDPOINTS:
        if not budget_ok(reserve=20):
            break
        r = http_get(endpoint)
        if not r:
            continue
        try:
            ids = r.json()[:HN_IDS_PER_FEED]
        except Exception:
            continue
        for item_id in ids:
            if not budget_ok(reserve=20):
                return out
            if item_id in seen_ids:
                continue
            seen_ids.add(item_id)
            item_r = http_get(f'https://hacker-news.firebaseio.com/v0/item/{item_id}.json')
            if not item_r:
                continue
            try:
                obj = item_r.json()
            except Exception:
                continue
            ts = obj.get('time')
            dt = datetime.fromtimestamp(ts, tz=UTC) if ts else None
            if not recent_enough(dt):
                continue
            title = obj.get('title') or ''
            link = obj.get('url') or f'https://news.ycombinator.com/item?id={item_id}'
            text = clean_html(obj.get('text') or '')
            metadata = {'description': None}
            if obj.get('url') and not text and metadata_fetches < HN_METADATA_FETCH_LIMIT and budget_ok(reserve=20):
                metadata = fetch_page_metadata(link)
                metadata_fetches += 1
            hn_score = obj.get('score', 0)
            hn_comments = obj.get('descendants', 0)
            fallback_summary = f"Linked article picked up strong Hacker News discussion ({hn_score} points, {hn_comments} comments) in the last day."
            summary = summarize(text or metadata.get('description') or fallback_summary)
            score, rationale, topic = score_news(title, summary, source_name, link)
            if obj.get('score', 0) >= 100:
                score = min(10.0, round(score + 0.7, 1))
                rationale = rationale + ['strong Hacker News engagement']
            out.append(Item(kind='news', source=source_name, title=title, url=link, published=dt.isoformat() if dt else None, summary=summary, score=score, rationale=rationale[:3], topic=topic, confidence='medium'))
    return out


def dedupe(items: Iterable[Item]) -> list[Item]:
    best: dict[str, Item] = {}
    for item in items:
        key = normalized_title(item.title)
        if not key:
            continue
        if key not in best or item.score > best[key].score:
            best[key] = item
    return list(best.values())


def collapse_similar_items(items: list[Item]) -> list[Item]:
    collapsed: list[Item] = []
    for item in sort_items(items):
        if item.kind not in {'news', 'repo'}:
            collapsed.append(item)
            continue
        merged = False
        for existing in collapsed:
            if existing.kind != item.kind or existing.topic != item.topic:
                continue
            same_url = existing.url == item.url
            similar_title = title_similarity(existing.title, item.title) >= 0.5
            if not same_url and not similar_title:
                continue
            if item.score > existing.score:
                existing.title = item.title
                existing.url = item.url
                existing.summary = item.summary
                existing.score = item.score
                existing.source = item.source
                existing.published = item.published
                existing.confidence = item.confidence
            existing.rationale = unique_preserve(existing.rationale + item.rationale + [f'also covered by {item.source}'])
            merged = True
            break
        if not merged:
            collapsed.append(item)
    return collapsed


def sort_items(items: list[Item]) -> list[Item]:
    def key(i: Item):
        dt = parse_dt(i.published) if i.published else None
        ts = dt.timestamp() if dt else 0
        return (i.score, ts)
    return sorted(items, key=key, reverse=True)


def format_report_summary(text: str, limit: int = 280) -> str:
    text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text or '')
    text = re.sub(r'(^|\s)#{1,6}\s*', r'\1', text)
    text = re.sub(r'(^|\s)>\s*', r'\1', text)
    text = text.replace('**', '').replace('__', '').replace('---', ' ')
    return summarize(text, limit=limit)


def build_report(news_items: list[Item], video_items: list[Item], discovery_items: list[Item], radar_items: list[Item], notes: list[str]) -> str:
    top_news = [i for i in news_items if i.score >= 6.4][:6]
    top_videos = [i for i in video_items if i.score >= 7.0][:2]
    repo_radar = radar_items[:3]

    lines = ['# Morning Brief', '']

    def add_section(title: str, items: list[Item], *, link_label: str = 'Read more') -> None:
        if not items:
            return
        lines.append(f'## {title}')
        lines.append('')
        for item in items:
            lines.append(f'**{item.title}**')
            lines.append('')
            lines.append(format_report_summary(item.summary))
            lines.append('')
            lines.append(f'[{link_label}]({item.url})')
            lines.append('')

    add_section('News', top_news)
    add_section('Releases', repo_radar)
    add_section('Videos', top_videos, link_label='Watch')
    return '\n'.join(lines).rstrip()


def main() -> int:
    notes: list[str] = []
    news_items: list[Item] = []
    video_items: list[Item] = []
    discovery_items: list[Item] = []
    radar_items: list[Item] = []
    video_stats: Counter = Counter()

    for name, url in RSS_SOURCES:
        if not budget_ok(reserve=45):
            notes.append('Runtime budget cut feed collection short')
            break
        items = parse_rss(url, name, 'news')
        if not items:
            notes.append(f'{name} feed unavailable or empty')
        news_items.extend(items)
        time.sleep(0.15)

    for name, url in REDDIT_FEEDS:
        if not budget_ok(reserve=40):
            notes.append('Runtime budget skipped lower-priority community feeds')
            break
        items = parse_rss(url, name, 'news')
        if items:
            for item in items:
                item.confidence = 'medium-low'
            news_items.extend(items)
        else:
            notes.append(f'{name} inaccessible or empty')
        time.sleep(0.15)

    hn_items = fetch_hn()
    if hn_items:
        news_items.extend(hn_items)
    else:
        notes.append('Hacker News API unavailable or empty')

    strong_news_count = sum(1 for item in news_items if item.score >= 7.2)
    if strong_news_count < 4 and budget_ok(reserve=MIN_SECONDS_FOR_DDG):
        discovered, discovery_stats = fetch_ddg_discovery_items()
        if discovered:
            news_items, discovery_items, corroborated = merge_discovery_items(news_items, discovered)
            if discovery_items:
                notes.insert(0, f'DDG discovery added {len(discovery_items)} outside-feed story(s)')
            if corroborated:
                notes.insert(0, f'DDG discovery corroborated {corroborated} story(s)')
        elif discovery_stats['queries_run']:
            notes.append('DDG discovery ran but found no additional high-signal stories')
        else:
            notes.append('DDG discovery layer unavailable')
    else:
        discovery_stats = Counter()
        notes.append('DDG discovery skipped because feed signal was already strong')

    radar_items, github_mode, github_stats = fetch_github_radar_items()
    if radar_items:
        notes.insert(0, f'GitHub radar surfaced {len(radar_items)} repo/release item(s)')
    if github_mode != 'gh':
        notes.append('GitHub radar is using the public API fallback because gh auth login is not set yet')

    for creator, url in YOUTUBE_RSS:
        if not budget_ok(reserve=MIN_SECONDS_FOR_VIDEO_ENRICH):
            notes.append('Runtime budget skipped some video feed collection')
            break
        items = parse_rss(url, creator, 'video')
        if items:
            video_items.extend(items)
        time.sleep(0.15)

    news_items = sort_items(collapse_similar_items(dedupe(news_items)))[:MAX_NEWS]
    video_items = sort_items(dedupe(video_items))[:MAX_VIDEOS]
    for item in video_items[:VIDEO_ENRICH_LIMIT]:
        if not budget_ok(reserve=8):
            notes.append('Runtime budget skipped some video transcript enrichment')
            break
        enrich_video_item(item, video_stats)
        time.sleep(0.2)
    video_items = sort_items(video_items)[:MAX_VIDEOS]

    if video_stats['transcripts_retrieved']:
        notes.insert(0, f"YouTube transcript helper retrieved direct transcripts for {video_stats['transcripts_retrieved']} video(s)")
    if video_stats['alternate_transcript_source_hits']:
        notes.insert(0, f"Alternate transcript sources contributed to {video_stats['alternate_transcript_source_hits']} video(s)")
    elif video_stats['transcripts_blocked_by_youtube']:
        notes.insert(0, f"YouTube blocked transcript extraction for {video_stats['transcripts_blocked_by_youtube']} video(s); metadata fallback used")

    filtered_notes = []
    for note in notes:
        lower = note.lower()
        if any(fragment in lower for fragment in (
            'unavailable or empty',
            'inaccessible or empty',
            'had no fresh videos',
            'found no additional high-signal stories',
            'ddg discovery skipped because feed signal was already strong',
        )):
            continue
        filtered_notes.append(note)

    report = build_report(news_items, video_items, discovery_items, radar_items, filtered_notes[:10])
    stamp = NOW.strftime('%Y%m%dT%H%M%SZ')
    report_path = OUT_DIR / f'daily-briefing-{stamp}.md'
    data_path = OUT_DIR / f'daily-briefing-{stamp}.json'
    latest_path = OUT_DIR / 'daily-briefing-latest.md'
    latest_json = OUT_DIR / 'daily-briefing-latest.json'

    payload = {
        'generated_at': NOW.isoformat(),
        'window_start': SINCE.isoformat(),
        'window_end': NOW.isoformat(),
        'news_items': [asdict(i) for i in news_items],
        'video_items': [asdict(i) for i in video_items],
        'discovery_items': [asdict(i) for i in discovery_items],
        'radar_items': [asdict(i) for i in radar_items],
        'github_mode': github_mode,
        'notes': filtered_notes,
    }
    report_path.write_text(report + '\n')
    latest_path.write_text(report + '\n')
    data_path.write_text(json.dumps(payload, indent=2) + '\n')
    latest_json.write_text(json.dumps(payload, indent=2) + '\n')

    print(report)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
