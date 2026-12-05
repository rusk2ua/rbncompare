// Draws stats/bg.json: great-circle paths from compared stations to the skimmers that heard them, plus the RBN
// nodes, on an equirectangular world. Used for the home-page background and the map on /stats/.
// No libraries, no inline styles (the site's CSP allows only CSSOM changes from this file).
(function () {
  'use strict';
  const RAD = Math.PI / 180;

  function greatCircle(la1, lo1, la2, lo2, n) {
    const p1 = [Math.cos(la1 * RAD) * Math.cos(lo1 * RAD), Math.cos(la1 * RAD) * Math.sin(lo1 * RAD), Math.sin(la1 * RAD)];
    const p2 = [Math.cos(la2 * RAD) * Math.cos(lo2 * RAD), Math.cos(la2 * RAD) * Math.sin(lo2 * RAD), Math.sin(la2 * RAD)];
    const d = Math.acos(Math.min(1, Math.max(-1, p1[0] * p2[0] + p1[1] * p2[1] + p1[2] * p2[2])));
    const out = [];
    for (let i = 0; i <= n; i++) {
      const t = i / n;
      let a = 1 - t, b = t;
      if (d > 1e-6) { a = Math.sin((1 - t) * d) / Math.sin(d); b = Math.sin(t * d) / Math.sin(d); }
      const x = a * p1[0] + b * p2[0], y = a * p1[1] + b * p2[1], z = a * p1[2] + b * p2[2];
      out.push([Math.atan2(z, Math.hypot(x, y)) / RAD, Math.atan2(y, x) / RAD]);
    }
    return out;
  }

  function colour(name, fallback) {
    const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return v || fallback;
  }

  function rgba(hex, a) {
    const h = hex.replace('#', '');
    const n = parseInt(h.length === 3 ? h.split('').map((c) => c + c).join('') : h, 16);
    return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
  }

  // opts: {centerLon, centerLat, latSpan, strength (0..1), animate, fit: 'cover'|'width'}
  function draw(canvas, data, opts) {
    const o = Object.assign({ centerLon: -30, centerLat: 30, latSpan: 120, strength: 1, animate: true, fit: 'cover' }, opts);
    const ctx = canvas.getContext('2d');
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    let W = 0, H = 0, scale = 1, routes = [], base = null, raf = 0, pulses = [], last = 0;
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)');

    const project = (lat, lon) => {
      let dl = lon - o.centerLon;
      dl = ((dl + 540) % 360) - 180;
      return [W / 2 + dl * scale, H / 2 - (lat - o.centerLat) * scale];
    };

    function build() {
      const rect = canvas.getBoundingClientRect();
      W = Math.max(1, rect.width); H = Math.max(1, rect.height);
      canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
      scale = o.fit === 'width' ? W / 360 : Math.max(W / 360, H / o.latSpan);
      const max = Math.max(1, ...data.paths.map((p) => p[4]));
      routes = data.paths.map(([la, lo, kla, klo, n]) => {
        const pts = greatCircle(la, lo, kla, klo, 40).map(([a, b]) => project(a, b));
        return { pts, w: Math.log1p(n) / Math.log1p(max), from: project(la, lo), to: project(kla, klo) };
      });
      const accent = colour('--accent', '#2a78d6');
      const fg = colour('--muted', '#5c5b56');
      base = document.createElement('canvas');
      base.width = canvas.width; base.height = canvas.height;
      const b = base.getContext('2d');
      b.scale(dpr, dpr);
      b.lineCap = 'round';
      // graticule
      b.strokeStyle = rgba(fg, 0.07 * o.strength);
      b.lineWidth = 1;
      for (let lon = -180; lon < 180; lon += 30) {
        for (let k = 0; k < 2; k++) {
          const x = project(0, lon)[0] + k * 360 * scale;
          if (x < -1 || x > W + 1) continue;
          b.beginPath(); b.moveTo(x, 0); b.lineTo(x, H); b.stroke();
        }
      }
      for (let lat = -60; lat <= 80; lat += 30) {
        const y = project(lat, 0)[1];
        b.beginPath(); b.moveTo(0, y); b.lineTo(W, y); b.stroke();
      }
      // RBN nodes
      b.fillStyle = rgba(fg, 0.28 * o.strength);
      for (const [la, lo] of data.nodes || []) {
        const [x, y] = project(la, lo);
        b.beginPath(); b.arc(x, y, 1.3, 0, 2 * Math.PI); b.fill();
      }
      // paths, faint to strong by spot count (log scale), drawn weakest first
      routes.slice().sort((p, q) => p.w - q.w).forEach((r) => {
        b.strokeStyle = rgba(accent, (0.04 + 0.22 * r.w) * o.strength);
        b.lineWidth = 0.6 + 1.2 * r.w;
        b.beginPath();
        r.pts.forEach(([x, y], i) => {
          const jump = i && Math.abs(x - r.pts[i - 1][0]) > W / 2;
          if (i === 0 || jump) b.moveTo(x, y); else b.lineTo(x, y);
        });
        b.stroke();
      });
      // station ends
      b.fillStyle = rgba(accent, 0.55 * o.strength);
      const seen = new Set();
      for (const r of routes) {
        const key = r.from.join();
        if (seen.has(key)) continue;
        seen.add(key);
        b.beginPath(); b.arc(r.from[0], r.from[1], 2.6, 0, 2 * Math.PI); b.fill();
      }
      pulses = [];
    }

    function frame(t) {
      raf = 0;
      const anim = o.animate && !reduce.matches && routes.length && !document.hidden;
      if (anim && t - last < 33) { raf = requestAnimationFrame(frame); return; }   // about 30 frames a second
      last = t;
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(base, 0, 0);
      if (!anim) return;
      ctx.scale(dpr, dpr);
      const accent = colour('--accent', '#2a78d6');
      // keep ~30 signals in flight, weighted to the busier paths
      while (pulses.length < Math.min(30, routes.length)) {
        let r = routes[Math.floor(Math.random() * routes.length)];
        if (Math.random() > r.w + 0.15) r = routes[Math.floor(Math.random() * routes.length)];
        pulses.push({ r, s: 0, v: 0.004 + Math.random() * 0.006 });
      }
      pulses = pulses.filter((p) => (p.s += p.v) < 1);
      for (const p of pulses) {
        const pts = p.r.pts, f = p.s * (pts.length - 1), i = Math.floor(f), k = f - i;
        const a = pts[i], b = pts[Math.min(i + 1, pts.length - 1)];
        if (Math.abs(a[0] - b[0]) > W / 2) continue;
        const x = a[0] + (b[0] - a[0]) * k, y = a[1] + (b[1] - a[1]) * k;
        const alpha = Math.sin(Math.PI * p.s) * 0.7 * o.strength;
        ctx.fillStyle = rgba(accent, alpha);
        ctx.beginPath(); ctx.arc(x, y, 1.8, 0, 2 * Math.PI); ctx.fill();
      }
      raf = requestAnimationFrame(frame);
    }

    function redraw() {
      build();
      if (!raf) raf = requestAnimationFrame(frame);
    }

    redraw();
    let timer;
    window.addEventListener('resize', () => { clearTimeout(timer); timer = setTimeout(redraw, 200); });
    window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', redraw);
    document.addEventListener('visibilitychange', () => { if (!document.hidden && !raf) raf = requestAnimationFrame(frame); });
    reduce.addEventListener('change', () => { if (!raf) raf = requestAnimationFrame(frame); });
  }

  window.RbnPaths = { draw };
})();
