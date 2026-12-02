async function getJson(path) {
  const url = `${path}?ts=${Date.now()}`;
  const res = await fetch(url, { cache: 'no-store' });
  if (!res.ok) throw new Error(`failed to fetch ${path}: ${res.status}`);
  return res.json();
}

function scoreClass(score) {
  if (score >= 8.5) return 'score-hot';
  if (score >= 7) return 'score-warm';
  if (score >= 6) return 'score-cool';
  return 'score-low';
}

function formatDate(value) {
  if (!value) return 'unknown';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleString('en-US', {
    year: 'numeric', month: 'short', day: 'numeric',
    hour: 'numeric', minute: '2-digit', timeZoneName: 'short'
  });
}

function escapeHtml(text) {
  return String(text ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

function renderItems(targetId, items, { showVerdict = false } = {}) {
  const el = document.getElementById(targetId);
  if (!el) return;
  if (!items || !items.length) {
    el.innerHTML = '<div class="card"><p class="card-summary">No items in this lane right now.</p></div>';
    return;
  }
  el.innerHTML = items.map(item => {
    const published = item.published ? formatDate(item.published) : '';
    const verdict = showVerdict && item.worth_watching
      ? `<div class="watch-verdict">${escapeHtml(item.worth_watching)}</div>`
      : '';
    return `
      <article class="card">
        <div class="card-head">
          <h4 class="card-title"><a href="${escapeHtml(item.url)}" target="_blank" rel="noopener">${escapeHtml(item.title)}</a></h4>
          <div class="score-pill ${scoreClass(item.score)}">${escapeHtml(item.score)}/10</div>
        </div>
        <div class="card-meta">
          <span>${escapeHtml(item.source)}</span>
          <span>${escapeHtml(item.topic || 'mixed')}</span>
          ${published ? `<span>${escapeHtml(published)}</span>` : ''}
          <span>${escapeHtml(item.confidence || 'medium')} confidence</span>
        </div>
        <p class="card-summary">${escapeHtml(item.summary)}</p>
        ${verdict}
      </article>
    `;
  }).join('');
}

function renderTags(targetId, obj) {
  const el = document.getElementById(targetId);
  if (!el) return;
  const entries = Object.entries(obj || {});
  if (!entries.length) {
    el.innerHTML = '<span class="tag">none</span>';
    return;
  }
  el.innerHTML = entries.map(([key, value]) => `<span class="tag">${escapeHtml(key)}: ${escapeHtml(value)}</span>`).join('');
}

function renderNotes(targetId, notes) {
  const el = document.getElementById(targetId);
  if (!el) return;
  if (!notes || !notes.length) {
    el.innerHTML = '<li>No extra notes today.</li>';
    return;
  }
  el.innerHTML = notes.map(n => `<li>${escapeHtml(n)}</li>`).join('');
}

function renderHistory(entries) {
  const el = document.getElementById('historyList');
  if (!el) return;
  if (!entries || !entries.length) {
    el.innerHTML = '<div class="history-card"><p>No archived packets yet.</p></div>';
    return;
  }
  el.innerHTML = entries.map(entry => `
    <article class="history-card">
      <h4>${escapeHtml(entry.day_key)}</h4>
      <p>${escapeHtml(entry.headline || 'No headline')}</p>
      <div class="card-meta">
        <span>${escapeHtml(entry.news_reviewed)} news</span>
        <span>${escapeHtml(entry.videos_reviewed)} videos</span>
        <span>${escapeHtml(entry.watchworthy_count)} watchworthy</span>
      </div>
      <a href="${escapeHtml(entry.archive)}" target="_blank" rel="noopener">open archive json ↗</a>
    </article>
  `).join('');
}

async function main() {
  try {
    const [latest, history] = await Promise.all([
      getJson('data/latest.json'),
      getJson('data/history.json'),
    ]);

    document.title = latest.meta?.title || 'HAL // Signal Matrix';
    document.getElementById('generatedAt').textContent = `last uplink ${formatDate(latest.meta?.generated_at)}`;
    document.getElementById('marquee').textContent = `${latest.meta?.tagline || 'Daily signal digestion'} // ${latest.stats?.news_reviewed || 0} news items // ${latest.stats?.videos_reviewed || 0} videos // ${latest.stats?.watchworthy_count || 0} watchworthy // auto-refresh online`;

    document.getElementById('heroHeadline').textContent = latest.hero?.headline || 'Low-noise day in the signal matrix';
    document.getElementById('heroDek').textContent = latest.hero?.dek || 'No dek available.';
    document.getElementById('heroScore').textContent = latest.hero?.score ?? '--';
    const heroLink = document.getElementById('heroLink');
    heroLink.href = latest.hero?.url || '#';

    document.getElementById('statNews').textContent = latest.stats?.news_reviewed ?? 0;
    document.getElementById('statVideos').textContent = latest.stats?.videos_reviewed ?? 0;
    document.getElementById('statMustRead').textContent = latest.stats?.must_read_count ?? 0;
    document.getElementById('statWatchworthy').textContent = latest.stats?.watchworthy_count ?? 0;

    renderItems('topNews', latest.sections?.top_news || []);
    renderItems('discoveryList', latest.sections?.beyond_feeds || []);
    renderItems('repoRadarList', latest.sections?.repo_radar || []);
    renderItems('securityList', latest.sections?.security || []);
    renderItems('aiList', latest.sections?.ai || []);
    renderItems('videoList', latest.sections?.videos || [], { showVerdict: true });
    renderTags('topicCounts', latest.topic_counts || {});
    renderTags('sourceCounts', latest.source_counts || {});
    renderNotes('notesList', latest.notes || []);
    renderHistory(history.entries || []);
  } catch (error) {
    console.error(error);
    document.getElementById('heroHeadline').textContent = 'Dashboard uplink failure';
    document.getElementById('heroDek').textContent = `The data fetch failed: ${error.message}`;
  }
}

main();
setInterval(main, 300000);
