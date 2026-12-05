// rbncompare stats dashboard: renders data.json (rebuilt hourly by the stats function) and the path map from
// bg.json. Same design as the 10 GHz analyzer's dashboard. No libraries and no inline scripts or styles (CSP).
(function () {
  'use strict';

  const LABELS = {
    soab: 'Single op, all band', sosb: 'Single op, single band', ms: 'Multi-single', m2: 'Multi-two',
    mm: 'Multi-multi', checklog: 'Checklog / not stated',
    pdf: 'PDF report', html: 'Web page (HTML)', xlsx: 'Excel workbook', csv: 'CSV tables', png: 'Infographic (PNG)',
    state: 'State or province', section: 'ARRL/RAC section', grid: 'Grid square', none: 'Not given',
    ok: 'Stored', exists: 'Already on file', rejected: 'Rejected (not an RBN file)', error: 'Failed',
    'NA-E': 'North America, east', 'NA-W': 'North America, west', EU: 'Europe', AS: 'Asia (not JA)',
    JA: 'Japan', OC: 'Oceania', SA: 'South America', AF: 'Africa',
  };
  const BANDS = ['160m', '80m', '40m', '20m', '15m', '10m'];

  const $ = (id) => document.getElementById(id);
  const fmt = (n) => (n == null ? '–' : Number(n).toLocaleString());
  const pct = (part, whole) => (whole ? Math.round((100 * part) / whole) + '%' : '–');

  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    Object.entries(attrs || {}).forEach(([k, v]) => {
      if (k === 'class') node.className = v;
      else if (k === 'text') node.textContent = v;
      else node.setAttribute(k, v);
    });
    children.flat().forEach((c) => c != null && node.append(c));
    return node;
  }

  function svg(tag, attrs) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    Object.entries(attrs || {}).forEach(([k, v]) => node.setAttribute(k, v));
    return node;
  }

  // ------------------------------------------------------------ tooltip
  const tip = $('tooltip');
  function showTip(text, x, y) {
    tip.textContent = text;
    tip.hidden = false;
    const w = tip.offsetWidth;
    tip.style.left = Math.min(window.innerWidth - w - 8, Math.max(8, x - w / 2)) + 'px';
    tip.style.top = Math.max(8, y - tip.offsetHeight - 12) + 'px';
  }
  function hideTip() { tip.hidden = true; }

  // ------------------------------------------------------------ tiles
  function tile(label, value, sub) {
    return el('div', { class: 'tile' },
      el('div', { class: 'label', text: label }),
      el('div', { class: 'value', text: value }),
      sub ? el('div', { class: 'sub', text: sub }) : null);
  }

  // ------------------------------------------------------------ daily bar chart
  function renderDaily(container, days, key, noun) {
    const width = Math.max(280, container.clientWidth);
    const height = 150;
    const pad = { top: 8, right: 4, bottom: 22, left: 34 };
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;
    const max = Math.max(1, ...days.map((d) => d[key]));
    // Round the top of the scale so the midpoint gridline is a whole number.
    const niceMax = max <= 5 ? max : Math.ceil(max / (max > 20 ? 10 : 2)) * (max > 20 ? 10 : 2);
    const step = plotW / days.length;
    const barW = Math.max(1, step - 2); // 2px surface gap between bars
    const y = (v) => pad.top + plotH - (v / niceMax) * plotH;

    const root = svg('svg', { viewBox: `0 0 ${width} ${height}`, height, role: 'img',
      'aria-label': `${noun} per day, maximum ${max}` });

    [0, niceMax / 2, niceMax].forEach((v) => {
      if (v !== Math.round(v) && niceMax <= 5) return;
      root.append(svg('line', { class: 'gridline', x1: pad.left, x2: width - pad.right, y1: y(v), y2: y(v) }));
      const label = svg('text', { class: 'axis-label', x: pad.left - 6, y: y(v) + 4, 'text-anchor': 'end' });
      label.textContent = Math.round(v);
      root.append(label);
    });

    let lastLabelX = -Infinity;
    days.forEach((d, i) => {
      const x = pad.left + i * step + 1;
      if ((d.date.endsWith('-01') || i === 0) && x - lastLabelX > 42) {
        lastLabelX = x;
        const label = svg('text', { class: 'axis-label', x, y: height - 6 });
        label.textContent = new Date(d.date + 'T00:00:00Z')
          .toLocaleDateString(undefined, { month: 'short', day: i === 0 && !d.date.endsWith('-01') ? 'numeric' : undefined, timeZone: 'UTC' });
        root.append(label);
      }
      const value = d[key];
      const hit = svg('rect', { class: 'hit', x: x - 1, y: pad.top, width: step, height: plotH });
      const text = `${d.date}: ${value} ${value === 1 ? noun.replace(/s$/, '') : noun}`;
      hit.addEventListener('mousemove', (e) => showTip(text, e.clientX, e.clientY));
      hit.addEventListener('mouseleave', hideTip);
      root.append(hit);
      if (value > 0) {
        const h = Math.max(2, plotH - (y(value) - pad.top));
        const r = Math.min(4, barW / 2, h / 2);
        const top = pad.top + plotH - h;
        const bottom = pad.top + plotH;
        // rounded data end (top), square baseline
        root.append(svg('path', {
          class: 'bar',
          d: `M${x},${bottom} V${top + r} Q${x},${top} ${x + r},${top} H${x + barW - r} ` +
             `Q${x + barW},${top} ${x + barW},${top + r} V${bottom} Z`,
        }));
      }
    });
    container.replaceChildren(root);
  }

  // ------------------------------------------------------------ horizontal bars
  function renderBars(id, counts, options) {
    const opts = options || {};
    const entries = Array.isArray(counts) ? counts : Object.entries(counts || {});
    const total = opts.total != null ? opts.total : entries.reduce((s, [, n]) => s + n, 0);
    const max = Math.max(1, ...entries.map(([, n]) => n));
    const label = opts.label || ((k) => LABELS[k] || k);
    const rows = entries.map(([key, n]) => {
      const fill = el('div', { class: 'fill' });
      fill.style.width = (100 * n) / max + '%';
      const row = el('div', { class: 'bar-row' },
        el('span', { class: 'name', text: label(key), title: label(key) }),
        el('div', { class: 'track' }, fill),
        el('span', { class: 'val', text: opts.noPct ? fmt(n) : `${fmt(n)} · ${pct(n, total)}` }));
      return row;
    });
    $(id).replaceChildren(...(rows.length ? rows : [el('div', { class: 'none', text: 'None yet' })]));
  }

  // ------------------------------------------------------------ tiles
  function renderTiles(d) {
    const t = d.totals;
    const secs = (s) => (s == null ? '–' : s < 90 ? `${Math.round(s)} s` : `${(s / 60).toFixed(1)} min`);
    $('tiles').replaceChildren(
      tile('Comparisons', fmt(t.comparisons), `${fmt(t.comparisons30d)} in the last 30 days`),
      tile('Users', fmt(t.users), `${fmt(t.stations)} stations compared`),
      tile('Home page visits', fmt(t.visits), `${fmt(t.visitors)} daily unique visitors`),
      tile('Spots compared', fmt(t.spots), 'confirmed RBN spots in reports'),
      tile('RBN days on file', fmt(t.rbnDays), `${fmt(t.rbnUploads)} uploads`),
      tile('Success rate', pct(t.ok, t.comparisons), `${fmt(t.errors)} failed`),
      tile('Run time', secs(t.medianSeconds), t.p90Seconds == null ? '' : `median · 90% under ${secs(t.p90Seconds)}`),
      tile('Cabrillo logs', fmt(t.cabrillo), `${fmt(t.extensions)} quota extensions`),
    );
  }

  function renderMonthly(rows) {
    $('monthly').querySelector('tbody').replaceChildren(...rows.slice().reverse().map((m) =>
      el('tr', {}, el('td', { text: m.month }), el('td', { text: fmt(m.visits) }),
        el('td', { text: fmt(m.comparisons) }), el('td', { text: fmt(m.uploads) }),
        el('td', { text: fmt(m.spots) }), el('td', { text: fmt(m.users) }))));
  }

  function renderMap() {
    fetch('bg.json', { cache: 'no-cache' }).then((r) => (r.ok ? r.json() : null)).then((bg) => {
      if (!bg || !window.RbnPaths) return;
      window.RbnPaths.draw($('map'), bg, { centerLon: 0, centerLat: 15, fit: 'width', strength: 1.6, animate: true });
      $('mapNote').textContent = `${fmt(bg.paths.length)} paths from ${fmt(bg.comparisons)} comparison${bg.comparisons === 1 ? '' : 's'}, ` +
        `${fmt(bg.spots)} spots; ${fmt((bg.nodes || []).length)} skimmer locations.`;
    }).catch(() => {});
  }

  // ------------------------------------------------------------ main
  function render(d) {
    const t = d.totals;
    $('meta').textContent = `Updated ${new Date(d.generated).toLocaleString()}` +
      (d.firstDay ? ` · data since ${d.firstDay}` : '');
    if (!t.comparisons && !t.visits) {
      $('empty').hidden = false;
      return;
    }
    $('content').hidden = false;
    renderTiles(d);
    renderMap();

    $('dailySpan').textContent = d.daily.length;
    const drawDaily = () => {
      renderDaily($('visitsChart'), d.daily, 'visits', 'visits');
      renderDaily($('comparisonsChart'), d.daily, 'comparisons', 'comparisons');
    };
    drawDaily();
    let resizeTimer;
    window.addEventListener('resize', () => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(drawDaily, 150);
    });
    renderMonthly(d.monthly);

    renderBars('contests', d.contests, { total: t.comparisons });
    renderBars('modes', d.modes);
    renderBars('uploads', d.uploads);
    const bands = BANDS.filter((b) => d.bands[b]).map((b) => [b, d.bands[b]])
      .concat(Object.entries(d.bands).filter(([b]) => !BANDS.includes(b)));
    renderBars('bands', bands);
    renderBars('regions', d.regions, { noPct: true });
    renderBars('stationsPer', Object.entries(d.stationsPer),
      { label: (k) => (k === '1' ? '1 station' : `${k} stations`) });
    renderBars('categories', d.categories);
    renderBars('withCabrillo', d.withCabrillo);
    renderBars('positionKinds', d.positionKinds);
    renderBars('outputs', ['pdf', 'html', 'xlsx', 'csv', 'png'].map((k) => [k, d.outputs[k] || 0]),
      { total: t.comparisons });
    renderBars('repeatUsers', d.repeatUsers);
    renderBars('errors', d.errors, { total: t.comparisons });
  }

  fetch('data.json', { cache: 'no-cache' })
    .then((r) => (r.ok ? r.json() : null))
    .then((d) => {
      if (d) render(d);
      else {
        $('meta').textContent = 'No statistics file yet.';
        $('empty').hidden = false;
      }
    })
    .catch(() => {
      $('meta').textContent = 'Could not load the statistics.';
      $('empty').hidden = false;
    });
})();
