/* rbncompare front end: Cognito sign-in (authorization code + PKCE), RBN and Cabrillo uploads straight to S3,
   and analysis jobs through /api. No libraries; CONFIG comes from config.js (written by deploy.sh). */
'use strict';

const CFG = window.RBNCOMPARE_CONFIG || {};
const REDIRECT = location.origin + '/';
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
const state = {me: null, contests: [], stations: []};

/* ------------------------------------------------------------------ auth */
const b64url = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
function randomString(n = 48) { const a = new Uint8Array(n); crypto.getRandomValues(a); return b64url(a); }

async function signIn() {
  const verifier = randomString(48);
  const st = randomString(16);
  sessionStorage.setItem('pkce', JSON.stringify({verifier, state: st}));
  const challenge = b64url(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier)));
  const q = new URLSearchParams({response_type: 'code', client_id: CFG.clientId, redirect_uri: REDIRECT,
    scope: 'openid email', code_challenge_method: 'S256', code_challenge: challenge, state: st});
  location.assign(`https://${CFG.cognitoDomain}/oauth2/authorize?${q}`);
}

// Invitation request (no sign-in). The server answers the same way for a new or a known address.
const invShown = Date.now();
async function requestInvite(e) {
  e.preventDefault();
  const out = $('#inv-status');
  const email = $('#inv-email').value.trim();
  const call = $('#inv-call').value.trim().toUpperCase();
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) { out.className = 'status bad'; out.textContent = 'Enter a valid email address.'; return; }
  if (!/^(?=.*[0-9])(?=.*[A-Z])[A-Z0-9/]{3,20}$/.test(call)) { out.className = 'status bad'; out.textContent = 'Enter your call sign.'; return; }
  $('#inv-send').disabled = true;
  out.className = 'status'; out.textContent = 'Sending…';
  try {
    const r = await fetch('api/invite-requests', {method: 'POST', headers: {'content-type': 'application/json'},
      body: JSON.stringify({email, call, note: $('#inv-note').value.trim(), website: $('#inv-website').value,
        elapsed: (Date.now() - invShown) / 1000})});
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error || `request failed (${r.status})`);
    out.className = 'status ok'; out.textContent = j.message;
    $('#invite-form').hidden = true;
  } catch (err) {
    out.className = 'status bad'; out.textContent = err.message.charAt(0).toUpperCase() + err.message.slice(1) + '.';
    $('#inv-send').disabled = false;
  }
}

function signOut() {
  localStorage.removeItem('tokens');
  const q = new URLSearchParams({client_id: CFG.clientId, logout_uri: REDIRECT});
  location.assign(`https://${CFG.cognitoDomain}/logout?${q}`);
}

async function tokenRequest(params) {
  const r = await fetch(`https://${CFG.cognitoDomain}/oauth2/token`, {method: 'POST',
    headers: {'content-type': 'application/x-www-form-urlencoded'},
    body: new URLSearchParams({client_id: CFG.clientId, ...params})});
  if (!r.ok) throw new Error('sign-in failed');
  const t = await r.json();
  const old = JSON.parse(localStorage.getItem('tokens') || '{}');
  const tokens = {access: t.access_token, id: t.id_token, refresh: t.refresh_token || old.refresh,
    exp: Date.now() + (t.expires_in - 60) * 1000};
  localStorage.setItem('tokens', JSON.stringify(tokens));
  return tokens;
}

async function handleRedirect() {
  const q = new URLSearchParams(location.search);
  if (!q.has('code')) return;
  const saved = JSON.parse(sessionStorage.getItem('pkce') || '{}');
  history.replaceState(null, '', '/');
  if (!saved.verifier || saved.state !== q.get('state')) return;
  sessionStorage.removeItem('pkce');
  await tokenRequest({grant_type: 'authorization_code', code: q.get('code'), redirect_uri: REDIRECT,
    code_verifier: saved.verifier});
}

async function accessToken() {
  let t = JSON.parse(localStorage.getItem('tokens') || 'null');
  if (!t) return null;
  if (Date.now() > t.exp) {
    if (!t.refresh) return null;
    try { t = await tokenRequest({grant_type: 'refresh_token', refresh_token: t.refresh}); }
    catch (e) { localStorage.removeItem('tokens'); return null; }
  }
  return t;
}

function emailFromIdToken(id) {
  try { return JSON.parse(atob(id.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))).email || ''; }
  catch (e) { return ''; }
}

async function api(method, path, body) {
  const t = await accessToken();
  if (!t) { showSignIn(); throw new Error('Please sign in again.'); }
  const r = await fetch(path, {method, headers: {authorization: `Bearer ${t.access}`,
    ...(body ? {'content-type': 'application/json'} : {})}, body: body ? JSON.stringify(body) : undefined});
  const j = await r.json().catch(() => ({}));
  if (r.status === 401) { showSignIn(); throw new Error('Please sign in again.'); }
  if (!r.ok) throw new Error(j.error || `request failed (${r.status})`);
  return j;
}

function showSignIn() { $('#signin').hidden = false; $('#app').hidden = true; $('#who').hidden = true; }

/* ------------------------------------------------------------------ helpers */
function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') e.className = v; else if (k === 'text') e.textContent = v; else e.setAttribute(k, v);
  }
  kids.forEach((k) => e.append(k));
  return e;
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const fmtDate = (s) => (s || '').replace('T', ' ').slice(0, 16);

function postToS3(post, file, onProgress) {
  return new Promise((resolve, reject) => {
    const fd = new FormData();
    Object.entries(post.fields).forEach(([k, v]) => fd.append(k, v));
    fd.append('file', file);
    const x = new XMLHttpRequest();
    x.open('POST', post.url);
    x.upload.onprogress = (e) => e.lengthComputable && onProgress && onProgress(e.loaded / e.total);
    x.onload = () => (x.status < 300 ? resolve() : reject(new Error(`upload refused (${x.status})`)));
    x.onerror = () => reject(new Error('upload failed (network)'));
    x.send(fd);
  });
}

/* ------------------------------------------------------------------ contests */
function currentContest() { return state.contests.find((c) => c.id === $('#contest').value); }

function renderContests(selectId) {
  const sel = $('#contest');
  const keep = selectId || sel.value;
  sel.replaceChildren();
  const ready = state.contests.filter((c) => c.ready).reverse();
  const partial = state.contests.filter((c) => c.analyzed && !c.ready && c.missing_days.length < c.days.length).reverse();
  if (!ready.length) sel.append(el('option', {value: '', text: 'No contest has RBN data yet: upload some below'}));
  const g1 = el('optgroup', {label: 'Ready'});
  ready.forEach((c) => g1.append(el('option', {value: c.id, text: `${c.name} (${c.start.slice(0, 10)})`})));
  if (ready.length) sel.append(g1);
  if (partial.length) {
    const g2 = el('optgroup', {label: 'Some days missing'});
    partial.forEach((c) => g2.append(el('option', {value: c.id, text: `${c.name} (${c.start.slice(0, 10)}): needs ${c.missing_days.join(', ')}`})));
    sel.append(g2);
  }
  const logs = state.contests.filter((c) => c.logs_only).reverse();
  if (logs.length) {
    const g3 = el('optgroup', {label: 'SSB: compared from the logs only'});
    logs.forEach((c) => g3.append(el('option', {value: c.id, text: `${c.name} (${c.start.slice(0, 10)})`})));
    sel.append(g3);
  }
  if (keep && state.contests.some((c) => c.id === keep)) sel.value = keep;
  contestChanged();
}

function contestChanged() {
  const c = currentContest();
  const info = $('#contest-info');
  if (!c) { info.textContent = ''; } else {
    const where = {grid: 'grid square (the exchange)', section: 'grid square, else ARRL/RAC section', state: 'grid square, else state or province'}[c.location];
    info.textContent = `${c.mode === 'MIXED' ? 'Mixed mode (CW and RTTY spots analyzed)' : c.mode} · ` +
      `${fmtDate(c.start)} to ${fmtDate(c.end)} UTC · bands ${c.bands.join(', ')} · exchange: ${c.exchange || 'n/a'} · ` +
      (c.logs_only ? 'compared from the logs only: the RBN doesn\'t spot SSB, so upload a Cabrillo log for every ' +
        'station; the report rescores and compares the logs (no signal or reach)' :
        `station location by ${where}` + (c.missing_days.length ? ` · RBN data still needed for ${c.missing_days.join(', ')}` : ''));
  }
  $('#regions-card').hidden = !!(c && c.logs_only);
  showCty(c);
  $$('.station').forEach(updateStationFields);
}

/* Country file for rescoring logs (ctyfiles.py): the release in force for the contest, or ask for it. */
const ctyName = (n, d) => `CTY-${n} (${new Date(d + 'T00:00:00Z').toLocaleDateString('en-GB', {day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC'})})`;
function showCty(c) {
  const box = $('#cty-box'), info = $('#cty-info');
  const k = c && c.cty;
  box.hidden = !k;
  $('#cty-status').textContent = '';
  if (!k) return;
  const link = el('a', {href: k.archive, target: '_blank', rel: 'noopener', text: k.archive.replace('https://www.', '').replace(/\/$/, '')});
  if (k.exact && !k.stale) {
    info.replaceChildren(`Logs are rescored with ${ctyName(k.use, k.use_date)}, the country file in force for this contest.`);
    $('#cty-file').parentElement.hidden = true;
    return;
  }
  if (k.exact) {
    info.replaceChildren(`Logs are rescored with ${ctyName(k.use, k.use_date)}, the latest country file this site has from before the contest. It's well before ${k.start}, so a later release was probably in force: if `,
      link, ` lists one released before ${k.start} (or up to a week after), download the zip and upload it here; it is checked and kept for everyone.`);
    $('#cty-file').parentElement.hidden = false;
    return;
  }
  $('#cty-file').parentElement.hidden = false;
  const want = k.want ? `${ctyName(k.want, k.want_date)}, the country file in force for this contest` :
    `the last country file released before ${k.start}`;
  const later = k.want && k.stale ? ` That's the latest one before the contest that this site knows of; if the archive lists a later one released before ${k.start}, use that instead.` : '';
  info.replaceChildren(`If you upload logs, rescoring works best with ${want}. Until someone uploads it, logs are rescored with ${ctyName(k.use, k.use_date)}, which may miss special calls of the time.${later} Download the zip from `,
    link, ' (the release list for that year) and upload it here: it is checked and kept for everyone.');
}

async function uploadCty(file) {
  const st = $('#cty-status');
  st.className = 'status';
  st.textContent = 'Uploading…';
  try {
    const up = await api('POST', '/api/uploads/cty', {filename: file.name, size: file.size});
    await postToS3(up.post, file);
    const r = await api('POST', `/api/cty/${up.id}`);
    await loadContests($('#contest').value);
    st.className = 'status ok';
    st.textContent = `${ctyName(r.number, r.date)} ${r.new ? 'added' : 'was already on file'}.`;
  } catch (e) {
    st.className = 'status bad';
    st.textContent = e.message;
  }
}

async function loadContests(selectId) {
  const r = await api('GET', '/api/contests');
  state.contests = r.contests;
  renderContests(selectId);
}

/* ------------------------------------------------------------------ RBN uploads */
async function uploadRbn(files) {
  const list = $('#rbn-progress');
  for (const f of files) {
    const li = el('li', {text: `${f.name}: starting…`});
    list.append(li);
    try {
      const up = await api('POST', '/api/uploads/rbn', {filename: f.name, size: f.size});
      await postToS3(up.post, f, (p) => { li.textContent = `${f.name}: uploading ${Math.round(p * 100)}%`; });
      li.textContent = `${f.name}: uploaded; reading the spots (about 30 s)…`;
      let s;
      for (let i = 0; i < 120; i++) {
        await sleep(i < 5 ? 3000 : 5000);
        s = await api('GET', `/api/uploads/${up.id}`);
        if (['ok', 'duplicate', 'error'].includes(s.status)) break;
      }
      if (!s || s.status === 'error' || !['ok', 'duplicate'].includes(s.status)) {
        li.className = 'bad';
        li.textContent = `${f.name}: ${s && s.message ? s.message : 'still processing; check back in a few minutes'}`;
        continue;
      }
      const matched = (s.contests || []);
      const analyzed = matched.filter((c) => c.analyzed);
      let msg = `${f.name}: ${s.message}`;
      if (!matched.length) {
        msg += ` No contest in the calendar covers ${s.day}; ask the site admin to add it.`;
        li.className = 'warn';
      } else if (!analyzed.length) {
        msg += ` ${s.day} is ${matched.map((c) => c.name).join(' / ')}, an SSB contest; the RBN does not spot SSB, so no RBN data is needed: choose it under "SSB: compared from the logs only" and upload each station's Cabrillo log.`;
        li.className = 'warn';
      } else {
        msg += ' Contest: ' + analyzed.map((c) => c.name + (c.ready ? ' (ready)' : ` (still needs ${c.missing_days.join(', ')})`)).join('; ');
        li.className = 'ok';
      }
      li.textContent = msg;
      const pick = analyzed.find((c) => c.ready) || analyzed[0];
      await loadContests(pick && pick.ready ? pick.id : undefined);
    } catch (e) {
      li.className = 'bad';
      li.textContent = `${f.name}: ${e.message}`;
    }
  }
  refreshUsage();
}

/* ------------------------------------------------------------------ stations */
function addStation(prefill) {
  if ($$('.station').length >= (state.me ? state.me.max_stations : 5)) return;
  const node = $('#station-tpl').content.firstElementChild.cloneNode(true);
  $('#stations').append(node);
  $('.cat', node).addEventListener('change', () => updateStationFields(node));
  // Rebuild the band list whenever it is opened, so it always matches the contest chosen above.
  ['focus', 'mousedown', 'touchstart'].forEach((ev) => $('.band', node).addEventListener(ev, () => {
    const b = $('.band', node);
    const c = currentContest();
    if (b.options.length !== 1 + (c ? c.bands.length : 0)) updateStationFields(node);
  }, {passive: true}));
  $('.remove', node).addEventListener('click', () => { node.remove(); renumber(); });
  $('.cab', node).addEventListener('change', (e) => e.target.files[0] && uploadCabrillo(node, e.target.files[0]));
  $('.call', node).addEventListener('input', (e) => { e.target.value = e.target.value.toUpperCase().replace(/\s/g, ''); });
  // A row keeps its log only while the call is that log's station: retyping the call for another station drops it,
  // so the new station's own log can be uploaded or offered from the public logs.
  $('.call', node).addEventListener('change', (e) => {
    const was = node.dataset.logCall;
    const now = e.target.value.trim().toUpperCase();
    if (!node.dataset.cabrillo || !was || !now || sameStation(now, was)) return;
    dropLog(node);
    const st = $('.cab-status', node);
    st.className = 'cab-status';
    st.textContent = `${was}'s log was removed from this row, since the call is now ${now}.`;
  });
  $('.pos-grid', node).addEventListener('input', (e) => { e.target.value = e.target.value.replace(/\s/g, ''); });
  updateStationFields(node);
  if (prefill) fillStation(node, prefill);
  renumber();
}

function renumber() {
  $$('.station').forEach((s, i) => { $('legend', s).textContent = i === 0 ? 'Station 1 (reference)' : `Station ${i + 1}`; });
  $('#add-station').disabled = $$('.station').length >= (state.me ? state.me.max_stations : 5);
}

const WATTS = {high: 1500, low: 100, qrp: 5};

function powerChoices(type, c) {
  let ch = ['soab', 'sosb'].includes(type) ? ['high', 'low', 'qrp']
    : ['ms', 'm2', 'mm'].includes(type) ? ((c && c.multi_power && c.multi_power[type]) || ['high']) : ['high'];
  const cap = c && c.max_power;
  if (cap) {
    const ok = ch.filter((p) => WATTS[p] <= WATTS[cap]);
    ch = ok.length ? ok : [cap];
  }
  return ch;
}

function updateStationFields(node) {
  const c = currentContest();
  const bands = c ? c.bands : [];
  const bandSel = $('.band', node);
  const keep = bandSel.value;
  bandSel.replaceChildren(el('option', {value: '', text: c && c.logs_only ? 'Detect from the log' : 'Detect from spots'}),
    ...bands.map((b) => el('option', {value: b, text: b})));
  bandSel.value = bands.includes(keep) ? keep : '';
  $('.band-wrap', node).hidden = $('.cat', node).value !== 'sosb';
  // Power: the categories this contest offers this kind of entry (server: analysis.power_choices). Hidden when
  // there is only one (most multi-ops: high power).
  const choices = powerChoices($('.cat', node).value, c);
  const pw = $('.power', node);
  Array.from(pw.options).forEach((o) => { o.hidden = o.disabled = !choices.includes(o.value); });
  if (!choices.includes(pw.value)) pw.value = choices[0];
  $('.power-wrap', node).hidden = choices.length < 2;
  // The grid field is always offered (most precise); the list is the fallback: sections for section contests,
  // otherwise states and provinces.
  const loc = c && c.location === 'section' ? 'section' : 'state';
  const sel = $('.pos-select', node);
  $('.pos-label', node).textContent = loc === 'section' ? 'or ARRL/RAC section' : 'or state / province';
  if (state.me && sel.dataset.kind !== loc) {
    const keepPos = sel.value;
    const opts = state.me.places[loc] || [];
    sel.replaceChildren(el('option', {value: '', text: 'Not given / outside W/VE'}),
      ...opts.map((o) => el('option', {value: o.code, text: `${o.code} – ${o.name}`})));
    sel.dataset.kind = loc;
    if (opts.some((o) => o.code === keepPos)) sel.value = keepPos;
  }
}

function fillStation(node, info) {
  if (info.call) $('.call', node).value = info.call;
  if (info.category) {
    $('.cat', node).value = info.category.type;
    updateStationFields(node);
    if (info.category.band) $('.band', node).value = info.category.band;
    if (info.category.power) $('.power', node).value = info.category.power;
    updateStationFields(node);
  }
  // Positions from a log: grid square first, then ARRL/RAC section, then state (the server applies the same order).
  const p = info.position || {};
  const sel = $('.pos-select', node);
  if (p.grid) $('.pos-grid', node).value = p.grid;
  const has = (v) => v && Array.from(sel.options).some((o) => o.value === v);
  const pick = [p.section, p.state, p.section && p.section.length === 2 ? p.section : null].find(has);
  if (pick) sel.value = pick;
}

async function uploadCabrillo(node, file) {
  const st = $('.cab-status', node);
  st.className = 'cab-status';
  st.textContent = 'Uploading…';
  try {
    const up = await api('POST', '/api/uploads/cabrillo', {filename: file.name, size: file.size});
    await postToS3(up.post, file);
    const s = await api('GET', `/api/cabrillo/${up.id}`);
    useLog(node, s, '');
  } catch (e) {
    delete node.dataset.cabrillo;
    st.className = 'cab-status bad';
    st.textContent = e.message;
  }
  refreshUsage();
}

function sameStation(a, b) {
  // K2XYZ and K2XYZ/P (or W1/K2XYZ) are the same station; another call is not.
  return a === b || a.split('/').includes(b) || b.split('/').includes(a);
}

function dropLog(node) {
  for (const k of ['cabrillo', 'logContest', 'logFirst', 'logLast', 'logCall', 'logModes']) delete node.dataset[k];
  $('.cab', node).value = '';
}

function useLog(node, s, from) {
  // A log for this station, uploaded or fetched from the sponsor's public logs (from: 'Public log from cqww.com. ').
  const st = $('.cab-status', node);
  node.dataset.cabrillo = s.id;
  node.dataset.logContest = (s.contest || '').trim().toUpperCase();
  node.dataset.logFirst = s.first || '';
  node.dataset.logLast = s.last || '';
  node.dataset.logCall = (s.call || '').trim().toUpperCase();
  node.dataset.logModes = JSON.stringify(s.modes || {});
  fillStation(node, s);
  st.className = 'cab-status ok';
  const b = s.position_best || {};
  st.textContent = from + `${s.call}: ${s.qsos.toLocaleString()} QSOs, ${fmtDate(s.first)} to ${fmtDate(s.last)}` +
    (s.contest ? ` (${s.contest})` : '') + '. Spots will be checked against this log. ' +
    (b.kind && b.kind !== 'none'
      ? `Location from the log: ${b.label}${b.kind === 'grid' ? ' (most precise)' : '; add the grid square if you know it'}.`
      : 'The log gives no location; enter the grid square if you know it.');
}

async function offerPublicLogs(c, stations, out) {
  // Stations with no uploaded log whose sponsor publishes one: offer it before the run. True if any was added.
  const noLog = stations.filter((s) => !s.cabrillo).map((s) => s.call);
  if (!c.public_logs || !noLog.length) return false;
  out.className = 'status';
  out.textContent = `Looking for public logs at ${c.public_logs}…`;
  let found = [];
  try { found = (await api('POST', '/api/publiclogs/check', {contest: c.id, calls: noLog})).found || []; } catch (e) { found = []; }
  out.textContent = '';
  if (!found.length) return false;
  const one = found.length === 1;
  if (!window.confirm(`No log was uploaded for ${found.join(', ')}, but ${c.public_logs} publishes ${one ? 'its' : 'their'} ` +
    `${c.name} log${one ? '' : 's'}.\n\nUse ${one ? 'it' : 'them'} in the analysis? Logs add scores, run and S&P, ` +
    'off time and the race between stations.')) return false;
  let added = false;
  for (const call of found) {
    const node = $$('.station').find((n) => $('.call', n).value.trim().toUpperCase() === call);
    if (!node) continue;
    try {
      const s = await api('POST', '/api/publiclogs', {contest: c.id, call});
      useLog(node, s, `Public log from ${s.source}. `);
      added = true;
    } catch (e) {
      const st = $('.cab-status', node);
      st.className = 'cab-status bad';
      st.textContent = e.message;
    }
  }
  refreshUsage();
  return added;
}

function readStations() {
  const c = currentContest();
  return $$('.station').map((n) => {
    const type = $('.cat', n).value;
    const sel = $('.pos-select', n);
    const grid = $('.pos-grid', n).value.trim().toUpperCase();
    const value = sel.value;
    return {call: $('.call', n).value.trim().toUpperCase(),
      category: {type, band: type === 'sosb' ? ($('.band', n).value || null) : null,
        power: $('.power', n).value},
      position: {grid, kind: value ? (sel.dataset.kind || 'state') : 'none', value},
      cabrillo: n.dataset.cabrillo || null};
  }).filter((s) => s.call);
}

/* ------------------------------------------------------------------ log checks */
// CONTEST: values from the WWROF Cabrillo 3.0 header examples (wwrof.org/cabrillo/cabrillo-v3-header/, read
// 2026-12-10). The tag is free text, so it is only checked for these contests; dates are checked for every contest.
const CABRILLO_TAG = {'cqww-cw': 'CQ-WW-CW', 'cqww-ssb': 'CQ-WW-SSB', 'cqww-rtty': 'CQ-WW-RTTY',
  'cqwpx-cw': 'CQ-WPX-CW', 'cqwpx-ssb': 'CQ-WPX-SSB', 'cqwpx-rtty': 'CQ-WPX-RTTY', 'arrldx-cw': 'ARRL-DX-CW',
  'arrldx-ssb': 'ARRL-DX-SSB', 'ss-cw': 'ARRL-SS-CW', 'ss-ssb': 'ARRL-SS-SSB', 'naqp-cw': 'NAQP-CW',
  'naqp-ssb': 'NAQP-SSB', 'naqp-rtty': 'NAQP-RTTY', 'iaru-hf': 'IARU-HF', 'arrl160': 'ARRL-160', 'arrl10': 'ARRL-10',
  'cq160-cw': 'CQ-160-CW'};
const utc = (s) => new Date(String(s).replace(' ', 'T').replace(/Z?$/, 'Z'));

function logProblems(c) {
  // Logs made for another contest than the one chosen, or for different contests: [sentence, ...].
  const out = [];
  const want = CABRILLO_TAG[c.id.replace(/-\d{4}(-\d\d)?$/, '')];
  const logs = $$('.station').filter((n) => n.dataset.cabrillo && $('.call', n).value.trim())
    .map((n) => ({call: $('.call', n).value.trim().toUpperCase(), tag: n.dataset.logContest || '',
      first: n.dataset.logFirst, last: n.dataset.logLast, logCall: n.dataset.logCall || '',
      modes: JSON.parse(n.dataset.logModes || '{}')}));
  const start = utc(c.start), end = utc(c.end);
  for (const l of logs) {
    if (l.first && l.last && (utc(l.first) > end || utc(l.last) < start)) {
      out.push(`${l.call}'s log has no QSOs in ${c.name} (${c.start.slice(0, 10)}): its QSOs run from ${fmtDate(l.first)} to ${fmtDate(l.last)} UTC.`);
    } else if (want && l.tag && l.tag !== want) {
      out.push(`${l.call}'s log says CONTEST: ${l.tag}, not ${want} (${c.name}).`);
    }
  }
  for (const l of logs) {
    // A log for another station (CALLSIGN: header) would screen this station's spots against someone else's QSOs.
    if (l.logCall && !sameStation(l.call, l.logCall)) {
      out.push(`The log in ${l.call}'s row is for ${l.logCall} (CALLSIGN: ${l.logCall}), so ${l.call} would be shown ` +
        `with ${l.logCall}'s QSOs` + (c.logs_only ? '.' : ', and its spots checked against them.'));
    }
    // Cabrillo QSO modes (wwrof.org/cabrillo/cabrillo-qso-data): PH and FM are voice, which the RBN doesn't spot.
    const n = Object.values(l.modes).reduce((a, b) => a + b, 0);
    const voice = (l.modes.PH || 0) + (l.modes.FM || 0);
    if (!c.logs_only && n && voice === n) {
      out.push(`${l.call}'s log is all phone (${n.toLocaleString()} QSOs). The RBN doesn't spot phone, so ${l.call} ` +
        'will appear only in the log results.');
    }
  }
  const tags = [...new Set(logs.map((l) => l.tag).filter(Boolean))];
  if (tags.length > 1) {
    out.push('The logs are from different contests: ' + tags.map((t) => `${t} (${logs.filter((l) => l.tag === t).map((l) => l.call).join(', ')})`).join('; ') + '.');
  }
  return out;
}

/* ------------------------------------------------------------------ jobs */
async function runJob() {
  const out = $('#run-status');
  const c = currentContest();
  let stations = readStations();
  const formats = $$('#formats input:checked').map((i) => i.value);
  const regions = $$('#regions input:checked').map((i) => i.value);
  const logsOnly = !!(c && c.logs_only);
  if (!regions.length && !logsOnly) { out.className = 'status bad'; out.textContent = 'Choose at least one skimmer region.'; return; }
  if (!c || !(c.ready || logsOnly)) { out.className = 'status bad'; out.textContent = 'Choose a contest that has all its RBN data.'; return; }
  if (!stations.length) { out.className = 'status bad'; out.textContent = 'Enter at least one call.'; return; }
  const problems = logProblems(c);
  if (problems.length && !window.confirm(problems.join('\n\n') + '\n\nRun the comparison anyway? QSOs outside the ' +
    'contest period are left out of the log analysis.')) {
    out.className = 'status bad';
    out.textContent = 'Not run: ' + problems.join(' ');
    return;
  }
  if (await offerPublicLogs(c, stations, out)) stations = readStations();
  const noLog = stations.filter((s) => !s.cabrillo).map((s) => s.call);
  if (logsOnly && noLog.length) {
    out.className = 'status bad';
    out.textContent = `${c.name} is compared from the logs alone: upload a Cabrillo log for ${noLog.join(', ')}.`;
    return;
  }
  $('#run').disabled = true;
  $('#new-comparison').disabled = true;
  out.className = 'status';
  out.textContent = '';
  const box = $('#run-progress'), bar = $('#run-bar'), stage = $('#run-stage'), clock = $('#run-elapsed');
  const t0 = Date.now();
  const tick = () => { const s = Math.round((Date.now() - t0) / 1000); clock.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')} elapsed`; };
  box.hidden = false; bar.removeAttribute('value'); stage.textContent = 'Queued…'; tick();
  const timer = setInterval(tick, 1000);
  try {
    const j = await api('POST', '/api/jobs', {contest: c.id, stations, formats, regions});
    await loadJobs();
    for (let i = 0; i < 400; i++) {
      await sleep(2000);
      const s = await api('GET', `/api/jobs/${j.id}`);
      if (s.steps) { bar.max = s.steps; bar.value = s.step || 0; }
      if (s.stage) stage.textContent = s.stage === 'Done' ? 'Done' : `${s.stage}…`;
      if (s.status === 'done') { out.className = 'status ok'; out.textContent = `Done in ${clock.textContent.replace(' elapsed', '')}: download below.`; break; }
      if (s.status === 'error') { out.className = 'status bad'; out.textContent = `The analysis failed: ${s.error}`; break; }
    }
    await loadJobs();
  } catch (e) {
    out.className = 'status bad';
    out.textContent = e.message;
  } finally {
    clearInterval(timer);
    box.hidden = true;
    $('#run').disabled = false;
    $('#new-comparison').disabled = false;
    refreshUsage();
  }
}

// Start over: blank stations, every region, the default outputs, no status. Keeps the contest (usually the same one).
function newComparison() {
  $('#stations').replaceChildren();
  addStation();
  addStation();
  $$('#regions input').forEach((i) => { i.checked = true; });
  $$('#formats input').forEach((i) => { i.checked = i.defaultChecked; });
  const out = $('#run-status');
  out.className = 'status';
  out.textContent = '';
  $('#stations').closest('.card').scrollIntoView({behavior: 'smooth', block: 'start'});
  $('.station .call').focus({preventScroll: true});
}

const LABELS = {all: 'Everything (zip)', pdf: 'PDF', html: 'Web page', xlsx: 'Excel', csv: 'CSV (zip)', png: 'Infographic'};

async function loadJobs() {
  const r = await api('GET', '/api/jobs');
  const box = $('#jobs');
  box.replaceChildren();
  if (!r.jobs.length) box.append(el('p', {class: 'hint', text: 'None yet.'}));
  for (const j of r.jobs) {
    const row = el('div', {class: 'job'});
    row.append(el('div', {class: 'title', text: `${j.contest_name}: ${j.calls.join(', ')}`}));
    const status = j.status === 'running' && j.stage ? `running (${j.stage.toLowerCase()})` : j.status;
    const meta = `${fmtDate(j.created)} UTC · ${status}` + (j.expires ? ` · deleted ${j.expires}` : '') +
      (j.regions && j.regions.length && j.regions.length < 8 ? ` · skimmers: ${j.regions.join(', ')}` : '') +
      (j.summary && j.summary.logs_only ? ' · logs only' : '') +
      (j.summary && j.summary.not_heard && j.summary.not_heard.length ? ` · not spotted: ${j.summary.not_heard.join(', ')}` : '');
    row.append(el('span', {class: 'meta', text: meta}));
    if (j.status === 'error') row.append(el('span', {class: 'meta bad', text: j.error || ''}));
    if (j.status === 'done') {
      const dl = el('span', {class: 'dl'});
      const b = el('button', {type: 'button', class: 'link', text: 'Get downloads'});
      b.addEventListener('click', async () => {
        const full = await api('GET', `/api/jobs/${j.id}`);
        // The all-in-one zip first, then the separate files in the usual order.
        const d = full.downloads || {};
        const order = Object.keys(LABELS).filter((f) => d[f]).concat(Object.keys(d).filter((f) => !(f in LABELS)));
        dl.replaceChildren(...order.map((f) => el('a', {href: d[f], text: LABELS[f] || f})));
      });
      dl.append(b);
      row.append(dl);
    }
    const del = el('button', {type: 'button', class: 'link', text: 'Delete'});
    del.addEventListener('click', async () => {
      if (!confirm('Delete this comparison, its downloads and any Cabrillo logs used?')) return;
      await api('DELETE', `/api/jobs/${j.id}`);
      loadJobs();
    });
    row.append(del);
    box.append(row);
  }
  $('#jobs-hint').textContent = state.me ? `Results and Cabrillo logs are deleted after ${state.me.retention_days} days. Download links work for an hour; click again for fresh ones.` : '';
}

async function refreshUsage() {
  try {
    state.me = await api('GET', '/api/me');
    const u = state.me.used_today, l = state.me.limits;
    $('#usage').textContent = state.me.unlimited
      ? `Today (UTC): ${u.rbn} RBN uploads, ${u.jobs} comparisons, ${u.cab} Cabrillo logs (admin: no daily limits).`
      : `Today (UTC): ${u.rbn}/${l.rbn} RBN uploads, ${u.jobs}/${l.jobs} comparisons, ${u.cab}/${l.cab} Cabrillo logs.`;
    renderQuota();
  } catch (e) { /* shown elsewhere */ }
}

function renderQuota() {
  const u = state.me.used_today.jobs, l = state.me.limits.jobs, x = state.me.extension;
  const btn = $('#extend'), note = $('#extend-note');
  if (state.me.unlimited) {
    $('#quota-line').textContent = `Today (UTC): ${u} comparisons (admin: no daily limit).`;
    btn.hidden = true;
    note.textContent = '';
    return;
  }
  $('#quota-line').textContent = `Today (UTC): ${u} of ${l} comparisons used, ${Math.max(0, l - u)} left.`;
  btn.textContent = `Request ${x.extra} more for today`;
  btn.hidden = !x.can_request;
  if (x.granted_today) note.textContent = `Includes ${x.extra} extra today (day ${x.streak} of ${x.max_days} in a row).`;
  else if (!x.can_request) note.textContent = `Extra comparisons are limited to ${x.max_days} days in a row; you can ask again tomorrow.`;
  else note.textContent = '';
}

async function requestExtension() {
  const btn = $('#extend');
  btn.disabled = true;
  try {
    state.me = await api('POST', '/api/quota/extension');
    await refreshUsage();
  } catch (e) {
    $('#extend-note').textContent = e.message;
  } finally {
    btn.disabled = false;
  }
}

/* ------------------------------------------------------------------ start */
async function start() {
  $('#signin-btn').addEventListener('click', signIn);
  $('#invite-form').addEventListener('submit', requestInvite);
  $('#inv-call').addEventListener('input', (e) => { e.target.value = e.target.value.toUpperCase().replace(/\s/g, ''); });
  $('#signout').addEventListener('click', signOut);
  if (!CFG.clientId) { $('#signin').hidden = false; $('#signin-btn').disabled = true; return; }
  try { await handleRedirect(); } catch (e) { /* fall through to sign in */ }
  const t = await accessToken();
  if (!t) { showSignIn(); return; }
  $('#who-email').textContent = emailFromIdToken(t.id);
  $('#who').hidden = false;
  $('#app').hidden = false;
  $('#signin').hidden = true;
  await refreshUsage();
  $('#contest').addEventListener('change', contestChanged);
  $('#rbn-files').addEventListener('change', (e) => { uploadRbn(Array.from(e.target.files)); e.target.value = ''; });
  $('#cty-file').addEventListener('change', (e) => { if (e.target.files[0]) uploadCty(e.target.files[0]); e.target.value = ''; });
  $('#add-station').addEventListener('click', () => addStation());
  $('#run').addEventListener('click', runJob);
  $('#new-comparison').addEventListener('click', newComparison);
  $('#extend').addEventListener('click', requestExtension);
  $('#regions-all').addEventListener('click', () => $$('#regions input').forEach((i) => { i.checked = true; }));
  await loadContests();
  addStation();
  addStation();
  await loadJobs();
}

/* ------------------------------------------------------------------ background and visit count */
// The background is drawn from stats/bg.json (rebuilt hourly): the paths from every station compared here to the
// skimmers that heard it, summed and rounded to 1 degree; no calls. The ping counts the visit, anonymously.
function background() {
  if (!new URLSearchParams(location.search).has('code')) {
    fetch('api/ping', {method: 'POST', body: '{}', keepalive: true}).catch(() => {});
  }
  fetch('stats/bg.json', {cache: 'no-cache'}).then((r) => (r.ok ? r.json() : null)).then((d) => {
    if (!d || !window.RbnPaths || !(d.paths.length || d.nodes.length)) return;
    window.RbnPaths.draw($('#bg'), d, {strength: 1, centerLon: -40, centerLat: 28, latSpan: 175});
    const n = d.comparisons;
    $('#bg-note').textContent = n
      ? `Background: ${d.paths.length.toLocaleString()} station-to-skimmer paths from ${n.toLocaleString()} ` +
        `comparison${n === 1 ? '' : 's'} run here (${d.spots.toLocaleString()} spots), and the RBN's skimmers. `
      : 'Background: the RBN\'s skimmers. Paths appear as comparisons are run. ';
  }).catch(() => {});
}

background();
start();
