// FLIGHT_DATA is injected inline by flight_detail.html
(function () {
  const m = FLIGHT_DATA;

  // ---------- Route map ----------
  const map = L.map('map', { scrollWheelZoom: false });
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; OpenStreetMap contributors',
    maxZoom: 18,
  }).addTo(map);

  const latlngs = m.route.map(p => [p[0], p[1]]);
  const routeLine = L.polyline(latlngs, { color: '#E8A33D', weight: 3, opacity: 0.9 }).addTo(map);
  map.fitBounds(routeLine.getBounds(), { padding: [20, 20] });

  L.circleMarker(m.start_point, { radius: 6, color: '#4FA48C', fillColor: '#4FA48C', fillOpacity: 1 })
    .addTo(map).bindTooltip('Takeoff');
  L.circleMarker(m.end_point, { radius: 6, color: '#C24E4E', fillColor: '#C24E4E', fillOpacity: 1 })
    .addTo(map).bindTooltip('Landing');

  // ---------- Shared chart styling ----------
  Chart.defaults.color = '#FFFFFF';
  Chart.defaults.font.weight = '600';
  Chart.defaults.font.family = "'Inter', sans-serif";
  const gridColor = 'rgba(255, 255, 255, 0.24)';

  const labels = m.series.map(pt => pt.t_min.toFixed(0));

  // ---------- Altitude vs time ----------
  new Chart(document.getElementById('altChart'), {
    type: 'line',
    data: {
      labels,
      datasets: [{
        label: 'Altitude (m)',
        data: m.series.map(pt => pt.alt),
        borderColor: '#6FCBB0',
        backgroundColor: 'rgba(111, 203, 176, 0.12)',
        fill: true,
        pointRadius: 0,
        borderWidth: 2,
        tension: 0.25,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { title: { display: true, text: 'Minutes elapsed', color: '#FFFFFF' }, ticks: { color: '#FFFFFF' }, grid: { color: gridColor } },
        y: { title: { display: true, text: 'Altitude (m)', color: '#FFFFFF' }, ticks: { color: '#FFFFFF' }, grid: { color: gridColor } },
      },
    },
  });

  // ---------- Speed vs time ----------
  new Chart(document.getElementById('speedChart'), {
    type: 'line',
    data: {
      labels,
      datasets: [{
        label: 'Speed (km/h)',
        data: m.series.map(pt => pt.speed),
        borderColor: '#E8A33D',
        backgroundColor: 'rgba(232, 163, 61, 0.12)',
        fill: true,
        pointRadius: 0,
        borderWidth: 2,
        tension: 0.25,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { title: { display: true, text: 'Minutes elapsed', color: '#FFFFFF' }, ticks: { color: '#FFFFFF' }, grid: { color: gridColor } },
        y: { title: { display: true, text: 'Speed (km/h)', color: '#FFFFFF' }, ticks: { color: '#FFFFFF' }, grid: { color: gridColor } },
      },
    },
  });
})();
