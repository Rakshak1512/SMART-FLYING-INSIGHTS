// FULL REPORT -> PDF (direct download, no print dialog).
//
// One click on any Download button of the Reports section produces ONE PDF
// that contains:
//   1. Pilot profile + training summary
//   2. Performance trends   (4 charts)
//   3. Flight comparison    (overlaid route map, radar chart, comparison table)
//   4. Every flight's detail (info, metrics, score gauges, GPS route map,
//      speed chart, altitude chart, climb/descent, observations, remark)
//
// Sharpness: text / tables / gauges are real vector objects in the PDF.
// Charts and maps are drawn on very large white-background canvases
// (2200 px wide, big bold dark labels) and stored LOSSLESS (PNG) so they stay
// crisp when zoomed or printed - no blur, no thin grey text.
//
// Data comes from  GET /api/report/full  (see app.py).
//
// Used by:
//   * Reports list page  -> every ".report-dl-btn" and "#downloadFullBtn"
//   * Report detail page -> "#downloadPdfBtn"
(function () {
  // ---------- helpers ----------
  const clean = (s) => String(s == null ? '' : s)
    .replace(/[–—]/g, '-')
    .replace(/→/g, '->')
    .replace(/[‘’]/g, "'")
    .replace(/[“”]/g, '"')
    .replace(/[^\x20-\x7E -ÿ]/g, '');

  const AMBER = [217, 138, 18], GREEN = [46, 139, 110], RED = [194, 78, 78];
  const INK = [20, 28, 42], GREY = [90, 98, 112], LINE = [190, 196, 205], TRACK = [226, 230, 236];
  const HEAD_BG = [236, 240, 245];
  const scoreColor = (v) => (v >= 75 ? GREEN : v >= 55 ? AMBER : RED);
  const num = (v, d = 1) => (v == null || isNaN(v) ? '-' : Number(v).toFixed(d));

  // distinct, high-contrast line colours (flight overlay + radar)
  const PALETTE = ['#D98A12', '#1F7A5E', '#C24E4E', '#6A4FB5', '#2B77B8', '#B5368A', '#6B7280', '#0E9AA7'];

  const FONT = 'Arial, Helvetica, sans-serif';
  const WHITE_BG = {
    id: 'whiteBg',
    beforeDraw(ch) {
      const x = ch.ctx; x.save(); x.fillStyle = '#ffffff'; x.fillRect(0, 0, ch.width, ch.height); x.restore();
    },
  };
  const axisStyle = (title) => ({
    title: { display: !!title, text: title, color: '#111', font: { size: 40, weight: '700', family: FONT } },
    ticks: { color: '#111', font: { size: 36, weight: '600', family: FONT }, maxTicksLimit: 9, padding: 10 },
    grid: { color: 'rgba(0,0,0,0.20)', lineWidth: 2 },
    border: { color: '#111', width: 3 },
  });

  // writes the value above every point (used on trend charts)
  const VALUE_LABELS = {
    id: 'valueLabels',
    afterDatasetsDraw(ch) {
      const x = ch.ctx;
      ch.data.datasets.forEach((ds, di) => {
        const meta = ch.getDatasetMeta(di);
        if (meta.data.length > 14) return;
        x.save();
        x.font = `700 34px ${FONT}`; x.fillStyle = '#111'; x.textAlign = 'center'; x.textBaseline = 'bottom';
        meta.data.forEach((pt, i) => {
          const v = ds.data[i];
          if (v == null) return;
          x.lineWidth = 8; x.strokeStyle = '#fff'; x.strokeText(String(v), pt.x, pt.y - 18);
          x.fillText(String(v), pt.x, pt.y - 18);
        });
        x.restore();
      });
    },
  };

  function renderChart(config, W, H) {
    const c = document.createElement('canvas');
    c.width = W; c.height = H;
    const chart = new Chart(c, config);
    const url = c.toDataURL('image/png');
    chart.destroy();
    return url;
  }

  // ---------- chart images ----------
  // Speed / altitude of one flight vs. minutes elapsed
  function seriesChartImage(m, values, label, color, fillColor) {
    return renderChart({
      type: 'line',
      data: {
        labels: m.series.map(pt => Number(pt.t_min).toFixed(0)),
        datasets: [{ data: values, borderColor: color, backgroundColor: fillColor, fill: true,
          pointRadius: 0, borderWidth: 7, tension: 0.2, spanGaps: true }],
      },
      options: {
        responsive: false, animation: false, devicePixelRatio: 1,
        layout: { padding: { top: 20, right: 30, bottom: 10, left: 10 } },
        plugins: { legend: { display: false } },
        scales: { x: axisStyle('Minutes elapsed'), y: axisStyle(label) },
      },
      plugins: [WHITE_BG],
    }, 2200, 880);
  }

  // Trend of one metric across flights
  function trendChartImage(labels, values, label, color, fillColor) {
    return renderChart({
      type: 'line',
      data: {
        labels,
        datasets: [{ data: values, borderColor: color, backgroundColor: fillColor, fill: true,
          pointRadius: 14, pointBackgroundColor: color, pointBorderColor: '#fff', pointBorderWidth: 5,
          borderWidth: 8, tension: 0.25 }],
      },
      options: {
        responsive: false, animation: false, devicePixelRatio: 1,
        layout: { padding: { top: 50, right: 60, bottom: 10, left: 10 } },
        plugins: { legend: { display: false } },
        scales: { x: axisStyle(''), y: Object.assign(axisStyle(label), { beginAtZero: false, grace: '10%' }) },
      },
      plugins: [WHITE_BG, VALUE_LABELS],
    }, 2200, 880);
  }

  // Radar: 4 scores per flight
  function radarImage(flights) {
    return renderChart({
      type: 'radar',
      data: {
        labels: ['Flight Stability', 'Speed Consistency', 'Altitude Stability', 'Overall Index'],
        datasets: flights.map((f, i) => ({
          label: `Flight ${f.display_id}`,
          data: [f.flight_stability_score, f.speed_consistency_score, f.altitude_stability_score, f.overall_index],
          borderColor: PALETTE[i % PALETTE.length],
          backgroundColor: PALETTE[i % PALETTE.length] + '22',
          pointBackgroundColor: PALETTE[i % PALETTE.length],
          pointRadius: 9, borderWidth: 7,
        })),
      },
      options: {
        responsive: false, animation: false, devicePixelRatio: 1,
        layout: { padding: 30 },
        scales: {
          r: {
            min: 0, max: 100,
            grid: { color: 'rgba(0,0,0,0.25)', lineWidth: 2 },
            angleLines: { color: 'rgba(0,0,0,0.25)', lineWidth: 2 },
            pointLabels: { color: '#111', font: { size: 44, weight: '700', family: FONT } },
            ticks: { display: true, stepSize: 25, color: '#111', backdropColor: 'rgba(255,255,255,0.85)',
              font: { size: 30, weight: '600', family: FONT } },
          },
        },
        plugins: {
          legend: { position: 'bottom', labels: { color: '#111', boxWidth: 44, boxHeight: 24, padding: 28,
            font: { size: 40, weight: '700', family: FONT } } },
        },
      },
      plugins: [WHITE_BG],
    }, 1900, 1500);
  }

  // ---------- route map image (no tiles needed, works offline) ----------
  // routes: [{ pts:[[lat,lng],...], color, label }]  ; markers: show Takeoff/Landing
  function routesImage(routes, markers, W, H, legend) {
    const padL = 190, padR = 90, padT = 70, padB = 140;
    const c = document.createElement('canvas');
    c.width = W; c.height = H;
    const g = c.getContext('2d');
    g.fillStyle = '#ffffff'; g.fillRect(0, 0, W, H);

    const all = [].concat(...routes.map(r => r.pts));
    if (!all.length) return c.toDataURL('image/png');
    const lats = all.map(p => p[0]), lngs = all.map(p => p[1]);
    const minLat = Math.min(...lats), maxLat = Math.max(...lats);
    const minLng = Math.min(...lngs), maxLng = Math.max(...lngs);
    const midLat = (minLat + maxLat) / 2;
    const kx = Math.cos(midLat * Math.PI / 180);
    const spanX = Math.max((maxLng - minLng) * kx, 1e-6);
    const spanY = Math.max(maxLat - minLat, 1e-6);
    const aw = W - padL - padR, ah = H - padT - padB;
    const scale = Math.min(aw / spanX, ah / spanY);
    const offX = padL + (aw - spanX * scale) / 2, offY = padT + (ah - spanY * scale) / 2;
    const proj = (lat, lng) => [offX + (lng - minLng) * kx * scale, H - padB - (offY - padT + (lat - minLat) * scale)];

    // frame + numbered grid
    g.fillStyle = '#f1f5f9'; g.fillRect(padL, padT, aw, ah);
    g.strokeStyle = '#111'; g.lineWidth = 3; g.strokeRect(padL, padT, aw, ah);
    g.font = `bold 34px ${FONT}`; g.fillStyle = '#111';
    const ticks = 5;
    for (let i = 0; i <= ticks; i++) {
      const f = i / ticks;
      const x = padL + f * aw, y = padT + f * ah;
      g.strokeStyle = 'rgba(0,0,0,0.18)'; g.lineWidth = 2;
      g.beginPath(); g.moveTo(x, padT); g.lineTo(x, padT + ah); g.stroke();
      g.beginPath(); g.moveTo(padL, y); g.lineTo(padL + aw, y); g.stroke();
      const lng = minLng - (offX - padL) / (kx * scale) + f * (aw / (kx * scale));
      const lat = maxLat + (offY - padT) / scale - f * (ah / scale);
      g.textAlign = 'center'; g.textBaseline = 'top';
      g.fillText(lng.toFixed(3), x, padT + ah + 14);
      g.textAlign = 'right'; g.textBaseline = 'middle';
      g.fillText(lat.toFixed(3), padL - 14, y);
    }
    g.textAlign = 'center'; g.textBaseline = 'top';
    g.font = `bold 36px ${FONT}`;
    g.fillText('Longitude', padL + aw / 2, padT + ah + 62);
    g.save(); g.translate(46, padT + ah / 2); g.rotate(-Math.PI / 2);
    g.textBaseline = 'middle'; g.fillText('Latitude', 0, 0); g.restore();

    // route lines
    g.lineJoin = 'round'; g.lineCap = 'round';
    routes.forEach(r => {
      g.strokeStyle = r.color; g.lineWidth = routes.length > 1 ? 8 : 10;
      g.beginPath();
      r.pts.forEach((p, i) => { const [x, y] = proj(p[0], p[1]); i ? g.lineTo(x, y) : g.moveTo(x, y); });
      g.stroke();
    });

    if (markers) {
      const dot = (pt, color, text, dx) => {
        const [x, y] = proj(pt[0], pt[1]);
        g.fillStyle = color; g.strokeStyle = '#fff'; g.lineWidth = 7;
        g.beginPath(); g.arc(x, y, 22, 0, Math.PI * 2); g.fill(); g.stroke();
        g.font = `bold 42px ${FONT}`; g.textBaseline = 'alphabetic';
        g.textAlign = dx > 0 ? 'left' : 'right';
        g.lineWidth = 8; g.strokeStyle = '#fff'; g.strokeText(text, x + dx, y - 26);
        g.fillStyle = '#111'; g.fillText(text, x + dx, y - 26);
      };
      dot(markers.start, '#2E8B6E', 'Takeoff', 30);
      dot(markers.end, '#C24E4E', 'Landing', -30);
    }

    if (legend) {
      // legend box, top-left inside the frame
      g.font = `bold 38px ${FONT}`;
      const rowH = 54, boxW = 330, boxH = routes.length * rowH + 26;
      const lx = padL + 24, ly = padT + 24;
      g.fillStyle = 'rgba(255,255,255,0.94)'; g.fillRect(lx, ly, boxW, boxH);
      g.strokeStyle = '#111'; g.lineWidth = 2; g.strokeRect(lx, ly, boxW, boxH);
      routes.forEach((r, i) => {
        const yy = ly + 13 + i * rowH + rowH / 2;
        g.strokeStyle = r.color; g.lineWidth = 12; g.beginPath(); g.moveTo(lx + 20, yy); g.lineTo(lx + 90, yy); g.stroke();
        g.fillStyle = '#111'; g.textAlign = 'left'; g.textBaseline = 'middle';
        g.fillText(r.label, lx + 108, yy);
      });
    }

    g.font = `bold 40px ${FONT}`; g.fillStyle = '#111'; g.textAlign = 'right'; g.textBaseline = 'top';
    g.fillText('N ↑', W - 20, 20);
    return c.toDataURL('image/png');
  }

  const flightRouteImage = (m) => routesImage(
    [{ pts: m.route, color: '#D98A12', label: '' }],
    { start: m.start_point, end: m.end_point }, 2200, 1100, false);

  const overlayRouteImage = (flights) => routesImage(
    flights.map((f, i) => ({ pts: f.route, color: PALETTE[i % PALETTE.length], label: `Flight ${f.display_id}` })),
    null, 2200, 1100, true);

  // ---------- PDF builder ----------
  function buildPdf(data) {
    const { jsPDF } = window.jspdf;
    const doc = new jsPDF({ unit: 'mm', format: 'a4', compress: true });
    const PW = 210, PH = 297, M = 14, CW = PW - 2 * M, BOTTOM = PH - 16;
    const imgW = CW - 12;
    let y = M;

    const profile = data.profile || {}, summary = data.summary || {}, trends = data.trends || {};
    const flights = data.flights || [];

    const setText = (rgb) => doc.setTextColor(rgb[0], rgb[1], rgb[2]);
    const newPage = () => { doc.addPage(); y = M; };
    const newPageIfNeeded = (h) => { if (y + h > BOTTOM) newPage(); };

    function section(title, h, draw) {
      newPageIfNeeded(h);
      doc.setDrawColor(LINE[0], LINE[1], LINE[2]); doc.setLineWidth(0.3);
      doc.roundedRect(M, y, CW, h, 2, 2, 'S');
      doc.setFont('helvetica', 'bold'); doc.setFontSize(12.5); setText(INK);
      doc.text(clean(title), M + 6, y + 8);
      draw(y + 14);
      y += h + 6;
    }

    // big coloured chapter banner (start of Profile / Trends / Compare / Flights)
    function chapter(eyebrow, title, sub) {
      newPage();
      doc.setFillColor(AMBER[0], AMBER[1], AMBER[2]); doc.rect(0, 0, PW, 3, 'F');
      doc.setFont('helvetica', 'bold'); doc.setFontSize(9.5); setText(AMBER);
      doc.text(clean(eyebrow), M, y + 4);
      doc.setFontSize(21); setText(INK);
      doc.text(clean(title), M, y + 13);
      let h = 19;
      if (sub) {
        doc.setFont('helvetica', 'normal'); doc.setFontSize(9.5); setText(GREY);
        doc.text(clean(sub), M, y + 19); h = 26;
      }
      y += h;
    }

    function stats(items, top) {
      const colW = (CW - 12) / items.length;
      items.forEach((it, i) => {
        const x = M + 6 + i * colW;
        doc.setFont('helvetica', 'bold'); doc.setFontSize(16); setText(INK);
        doc.text(clean(it.value), x, top + 6);
        if (it.unit) {
          const w = doc.getTextWidth(clean(it.value));
          doc.setFont('helvetica', 'normal'); doc.setFontSize(9.5); setText(GREY);
          doc.text(clean(it.unit), x + w + 1, top + 6);
        }
        doc.setFont('helvetica', 'normal'); doc.setFontSize(9); setText(GREY);
        doc.text(clean(it.label), x, top + 11.5);
      });
    }

    // ring gauge drawn from short thick line segments (vector, razor sharp)
    function gauge(cx, cy, r, v, col) {
      const seg = (a0, a1, rgb) => {
        doc.setDrawColor(rgb[0], rgb[1], rgb[2]);
        const steps = Math.max(2, Math.round(Math.abs(a1 - a0) / 3));
        for (let i = 0; i < steps; i++) {
          const t0 = (a0 + (a1 - a0) * i / steps) * Math.PI / 180;
          const t1 = (a0 + (a1 - a0) * (i + 1) / steps) * Math.PI / 180;
          doc.line(cx + r * Math.cos(t0), cy + r * Math.sin(t0), cx + r * Math.cos(t1), cy + r * Math.sin(t1));
        }
      };
      doc.setLineWidth(2.2); doc.setLineCap('butt');
      seg(-90, 270, TRACK);
      const val = Math.max(0, Math.min(100, v));
      if (val > 0) seg(-90, -90 + 360 * val / 100, col);
      doc.setFont('helvetica', 'bold'); doc.setFontSize(17); setText(col);
      doc.text(String(Math.round(v)), cx, cy + 2, { align: 'center' });
      doc.setFont('helvetica', 'normal'); doc.setFontSize(7.5); setText(GREY);
      doc.text('/ 100', cx, cy + 6.2, { align: 'center' });
    }

    // key / value rows (profile)
    function infoRows(rows, top) {
      let yy = top + 2;
      rows.forEach(([k, v]) => {
        doc.setFont('helvetica', 'normal'); doc.setFontSize(10); setText(GREY);
        doc.text(clean(k), M + 6, yy);
        doc.setFont('helvetica', 'bold'); setText(INK);
        const lines = doc.splitTextToSize(clean(v || '-'), CW - 62);
        lines.forEach((l, i) => doc.text(l, M + 56, yy + i * 5));
        yy += Math.max(1, lines.length) * 5 + 2.5;
      });
    }
    const infoHeight = (rows) => 14 + rows.reduce((a, [, v]) => {
      doc.setFont('helvetica', 'bold'); doc.setFontSize(10);
      return a + Math.max(1, doc.splitTextToSize(clean(v || '-'), CW - 62).length) * 5 + 2.5;
    }, 0) + 2;

    // w = drawn width in mm (default full width); ratio = height / width of the image
    function chartSection(title, image, ratio, footer, w) {
      const iw = w || imgW, ih = iw * ratio;
      const h = 14 + ih + (footer ? 12 : 4);
      section(title, h, (t) => {
        doc.addImage(image, 'PNG', M + 6 + (imgW - iw) / 2, t, iw, ih, undefined, 'FAST');
        if (footer) {
          doc.setFont('helvetica', 'bold'); doc.setFontSize(10); setText(INK);
          doc.text(clean(footer), M + 6, t + ih + 6);
        }
      });
    }

    // ===== COVER / HEADER =====
    doc.setFillColor(AMBER[0], AMBER[1], AMBER[2]); doc.rect(0, 0, PW, 3, 'F');
    doc.setFont('helvetica', 'bold'); doc.setFontSize(9.5); setText(AMBER);
    doc.text('SMART FLYING INSIGHTS', M, y + 4);
    doc.setFontSize(23); setText(INK);
    doc.text('Complete Flight Report', M, y + 14);
    doc.setFont('helvetica', 'normal'); doc.setFontSize(9.5); setText(GREY);
    doc.text(clean(`Pilot: ${profile.name || profile.pilot_id || '-'}   |   ${flights.length} flight(s)   |   Generated ${new Date().toLocaleString()}`), M, y + 20);
    y += 28;

    // ===== 1. PROFILE =====
    const rows = [
      ['Pilot ID', profile.pilot_id],
      ['Name', profile.name],
      ['Gender', profile.gender || 'Not specified'],
      ['Training info', profile.academic_info],
      ['Signed in via', `${profile.login_method === 'google' ? 'Google Account' : profile.login_method === 'phone' ? 'Phone Number' : (profile.login_method || '-')} (${profile.identifier || '-'})`],
      ['Account created', profile.created_at],
    ];
    section('Pilot profile', infoHeight(rows), (t) => infoRows(rows, t));

    section('Training summary', 28, (t) => stats([
      { value: String(summary.total_flights || 0), label: 'Flights' },
      { value: num(summary.total_hours, 1), unit: 'h', label: 'Flight hours' },
      { value: num(summary.total_distance_km, 1), unit: 'km', label: 'Total distance' },
      { value: num(summary.avg_perf_index, 1), label: 'Avg performance index' },
      { value: num(summary.avg_stability, 1), label: 'Avg stability' },
    ], t));

    // ===== 2. TRENDS =====
    if (flights.length) {
      chapter('TRENDS', 'Performance trends across flights', 'Values are written above every point.');
      chartSection('Performance Index across flights',
        trendChartImage(trends.labels, trends.overall_index, 'Overall Performance Index', '#D98A12', 'rgba(232,163,61,0.20)'), 0.4);
      chartSection('Stability Score across flights',
        trendChartImage(trends.labels, trends.stability, 'Stability Score', '#1F7A5E', 'rgba(79,164,140,0.22)'), 0.4);
      chartSection('Average speed across flights',
        trendChartImage(trends.labels, trends.avg_speed, 'Average Speed (km/h)', '#2B77B8', 'rgba(43,119,184,0.18)'), 0.4);
      chartSection('Flight duration (minutes)',
        trendChartImage(trends.labels, trends.duration_min, 'Duration (min)', '#C24E4E', 'rgba(194,78,78,0.18)'), 0.4);

      // ===== 3. COMPARE =====
      chapter('SIDE-BY-SIDE', 'Flight comparison');
      chartSection('All flight routes overlaid', overlayRouteImage(flights), 0.5);
      chartSection('Performance profile', radarImage(flights), 1500 / 1900, null, 135);
      compareTable(flights);
    }

    function compareTable(list) {
      const cols = [
        ['Flight', 17, 'left'], ['Duration', 20, 'right'], ['Distance', 21, 'right'], ['Avg speed', 22, 'right'],
        ['Max speed', 22, 'right'], ['Alt range (m)', 26, 'right'], ['Speed cons.', 18, 'right'],
        ['Alt stab.', 17, 'right'], ['Overall', 19, 'right'],
      ];
      const ROW = 8, HEAD = 10;
      const best = (key) => Math.max(...list.map(f => f[key]));
      const bSpeed = best('speed_consistency_score'), bAlt = best('altitude_stability_score'), bAll = best('overall_index');

      const header = (yy) => {
        doc.setFillColor(HEAD_BG[0], HEAD_BG[1], HEAD_BG[2]); doc.rect(M, yy, CW, HEAD, 'F');
        doc.setFont('helvetica', 'bold'); doc.setFontSize(8.5); setText(INK);
        let x = M;
        cols.forEach(([t, w, al]) => {
          doc.text(t, al === 'left' ? x + 2 : x + w - 2, yy + 6.5, { align: al });
          x += w;
        });
      };
      newPageIfNeeded(14 + HEAD + ROW * 2);
      doc.setFont('helvetica', 'bold'); doc.setFontSize(12.5); setText(INK);
      doc.text('Flight comparison table', M, y + 6);
      y += 10;
      header(y); y += HEAD;
      list.forEach((f) => {
        if (y + ROW > BOTTOM) { newPage(); header(y); y += HEAD; }
        const cells = [
          [`Flight ${f.display_id}`, false],
          [f.duration_hms, false],
          [`${f.total_distance_km} km`, false],
          [`${f.avg_speed_kmh} km/h`, false],
          [`${f.max_speed_kmh} km/h`, false],
          [`${f.min_alt_m} - ${f.max_alt_m}`, false],
          [String(f.speed_consistency_score), f.speed_consistency_score === bSpeed],
          [String(f.altitude_stability_score), f.altitude_stability_score === bAlt],
          [String(f.overall_index), f.overall_index === bAll],
        ];
        let x = M;
        cells.forEach(([txt, isBest], i) => {
          doc.setFont('helvetica', isBest || i === 0 ? 'bold' : 'normal'); doc.setFontSize(8.5);
          setText(isBest ? GREEN : INK);
          const [, w, al] = cols[i];
          doc.text(clean(txt), al === 'left' ? x + 2 : x + w - 2, y + 5.5, { align: al });
          x += w;
        });
        doc.setDrawColor(LINE[0], LINE[1], LINE[2]); doc.setLineWidth(0.2);
        doc.line(M, y + ROW, M + CW, y + ROW);
        y += ROW;
      });
      y += 3;
      doc.setFont('helvetica', 'normal'); doc.setFontSize(8.5); setText(GREY);
      doc.text('Green = best value in that column.', M, y + 3);
      y += 8;
    }

    // ===== 4. EVERY FLIGHT =====
    flights.forEach((m) => {
      const route = m.plan && m.plan.route_label ? m.plan.route_label : 'Uploaded flight';
      chapter('FLIGHT PERFORMANCE REPORT', `Flight ${m.display_id} - ${route}`);

      section('Flight information', 28, (t) => stats([
        { value: String(m.start_time).slice(0, 10), label: 'Date' },
        { value: m.duration_hms, label: 'Duration' },
        { value: String(m.point_count), label: 'GPS points' },
      ], t));

      section('Summary metrics', 28, (t) => stats([
        { value: String(m.total_distance_km), unit: 'km', label: 'Distance' },
        { value: String(m.avg_speed_kmh), unit: 'km/h', label: 'Avg speed' },
        { value: String(m.max_speed_kmh), unit: 'km/h', label: 'Max speed' },
        { value: `${m.min_alt_m} - ${m.max_alt_m}`, unit: 'm', label: 'Altitude range' },
      ], t));

      section('Performance Index & Stability Score', 46, (t) => {
        const items = [
          ['Performance Index', m.overall_index],
          ['Altitude Stability', m.altitude_stability_score],
          ['Flight Stability', m.flight_stability_score],
          ['Speed Consistency', m.speed_consistency_score],
        ];
        const colW = CW / 4;
        items.forEach(([label, v], i) => {
          const cx = M + colW * i + colW / 2;
          gauge(cx, t + 12, 9, v, scoreColor(v));
          doc.setFont('helvetica', 'normal'); doc.setFontSize(9.5); setText(INK);
          doc.text(label, cx, t + 28, { align: 'center' });
        });
      });

      chartSection('GPS route map', flightRouteImage(m), 0.5);

      const seriesSection = (title, key, label, unit, color, fill) => {
        const vals = m.series.map(p => p[key]);
        const nums = vals.filter(v => v != null && !isNaN(v));
        const mn = nums.length ? Math.min(...nums) : null;
        const mx = nums.length ? Math.max(...nums) : null;
        const av = nums.length ? nums.reduce((a, b) => a + b, 0) / nums.length : null;
        chartSection(title, seriesChartImage(m, vals, label, color, fill), 0.4,
          `Min: ${num(mn)} ${unit}     Average: ${num(av)} ${unit}     Max: ${num(mx)} ${unit}`);
      };
      seriesSection('Speed chart', 'speed', 'Speed (km/h)', 'km/h', '#D98A12', 'rgba(232,163,61,0.18)');
      seriesSection('Altitude chart', 'alt', 'Altitude (m)', 'm', '#1F7A5E', 'rgba(111,203,176,0.22)');

      section('Climb / descent information', 28, (t) => stats([
        { value: '+' + m.avg_climb_rate_ms, unit: 'm/s', label: 'Avg climb' },
        { value: String(m.avg_descent_rate_ms), unit: 'm/s', label: 'Avg descent' },
        { value: '+' + m.max_climb_rate_ms, unit: 'm/s', label: 'Peak climb' },
        { value: String(m.max_descent_rate_ms), unit: 'm/s', label: 'Peak descent' },
      ], t));

      // Automated observations (text wraps, box height follows the text)
      const ins = m.insights || {};
      const LH = 5;
      doc.setFont('helvetica', 'normal'); doc.setFontSize(10.5);
      const sum = doc.splitTextToSize(clean(ins.overall_summary || ''), CW - 12);
      const bullets = [...(ins.positive_observations || []), ...(ins.areas_to_review || [])]
        .map(b => doc.splitTextToSize(clean(b), CW - 22));
      const lines = sum.length + bullets.reduce((a, b) => a + b.length, 0);
      const h = 14 + lines * LH + bullets.length * 1.5 + 6;
      section('Automated observations', h, (t) => {
        doc.setFont('helvetica', 'normal'); doc.setFontSize(10.5); setText([40, 46, 58]);
        let yy = t + 3;
        sum.forEach(l => { doc.text(l, M + 6, yy); yy += LH; });
        yy += 1.5;
        bullets.forEach(b => {
          doc.text('-', M + 8, yy);
          b.forEach(l => { doc.text(l, M + 13, yy); yy += LH; });
          yy += 1.5;
        });
      });

      // Instructor remark (if present)
      if (m.remark && m.remark.remark) {
        doc.setFont('helvetica', 'normal'); doc.setFontSize(10.5);
        const rl = doc.splitTextToSize(clean(m.remark.remark), CW - 12);
        section('Instructor remark', 14 + rl.length * LH + 12, (t) => {
          doc.setFont('helvetica', 'normal'); doc.setFontSize(10.5); setText([40, 46, 58]);
          let yy = t + 3;
          rl.forEach(l => { doc.text(l, M + 6, yy); yy += LH; });
          doc.setFont('helvetica', 'bold'); doc.setFontSize(9.5); setText(GREY);
          doc.text(clean(`- ${m.remark.instructor_name || ''}${m.remark.instructor_title ? ', ' + m.remark.instructor_title : ''}`), M + 6, yy + 3);
        });
      }
    });

    // Footer on every page
    const n = doc.getNumberOfPages();
    for (let i = 1; i <= n; i++) {
      doc.setPage(i);
      doc.setFont('helvetica', 'normal'); doc.setFontSize(8.5); setText(GREY);
      doc.text('Smart Flying Insights - Complete Flight Report', M, PH - 8);
      doc.text(`Page ${i} of ${n}`, PW - M, PH - 8, { align: 'right' });
    }
    return doc;
  }

  async function downloadFullReport() {
    if (!window.jspdf || typeof Chart === 'undefined') {
      throw new Error('PDF library not loaded (check your internet connection and try again).');
    }
    const resp = await fetch('/api/report/full', { credentials: 'same-origin' });
    if (!resp.ok) throw new Error('Could not load report data (HTTP ' + resp.status + ').');
    const data = await resp.json();
    const stamp = new Date().toISOString().slice(0, 10);
    buildPdf(data).save(`FlightDash_Full_Report_${stamp}.pdf`);
  }

  function withBusy(btn, label, work) {
    const original = btn.textContent;
    btn.disabled = true; btn.textContent = label;
    return Promise.resolve()
      .then(() => new Promise(r => setTimeout(r, 30)))
      .then(work)
      .catch((err) => { console.error(err); alert('Could not create the PDF: ' + err.message); })
      .finally(() => { btn.disabled = false; btn.textContent = original; });
  }

  // Report detail page button + Reports list page buttons (all give the full report)
  document.addEventListener('click', (e) => {
    const btn = e.target.closest('.report-dl-btn, #downloadFullBtn, #downloadPdfBtn');
    if (!btn) return;
    e.preventDefault();
    withBusy(btn, 'Preparing PDF...', downloadFullReport);
  });
})();
