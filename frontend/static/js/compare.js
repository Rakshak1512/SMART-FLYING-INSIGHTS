(function () {
  const flights = FLIGHTS_DATA;
  const colors = ['#E8A33D', '#4FA48C', '#C24E4E', '#6FCBB0', '#B48EE0', '#4E9BC2'];

  // ---------- Overlay map ----------
  const map = L.map('compareMap', { scrollWheelZoom: false });
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; OpenStreetMap contributors',
    maxZoom: 18,
  }).addTo(map);

  const allBounds = [];
  flights.forEach((f, i) => {
    const latlngs = f.route.map(p => [p[0], p[1]]);
    const line = L.polyline(latlngs, { color: colors[i % colors.length], weight: 2.5, opacity: 0.85 })
      .addTo(map)
      .bindTooltip(`Flight ${f.display_id}`);
    allBounds.push(...latlngs);
  });
  if (allBounds.length) {
    map.fitBounds(allBounds, { padding: [20, 20] });
  }

  // ---------- Radar chart: normalised scores per flight ----------
  Chart.defaults.color = '#17223B';
  Chart.defaults.font.family = "'Inter', sans-serif";
  Chart.defaults.font.size = 12;
  Chart.defaults.font.weight = 600;

  new Chart(document.getElementById('radarChart'), {
    type: 'radar',
    data: {
      labels: ['Flight Stability', 'Speed Consistency', 'Altitude Stability', 'Overall Index'],
      datasets: flights.map((f, i) => ({
        label: `Flight ${f.display_id}`,
        data: [f.flight_stability_score, f.speed_consistency_score, f.altitude_stability_score, f.overall_index],
        borderColor: colors[i % colors.length],
        backgroundColor: 'transparent',
        pointBackgroundColor: colors[i % colors.length],
        borderWidth: 2,
      })),
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        r: {
          min: 0,
          max: 100,
          grid: { color: 'rgba(23, 34, 59, 0.12)' },
          angleLines: { color: 'rgba(23, 34, 59, 0.12)' },
          pointLabels: { font: { size: 12, weight: 700 } },
          ticks: { display: false },
        },
      },
      plugins: {
        legend: { position: 'bottom', labels: { boxWidth: 12, font: { size: 12, weight: 700 } } },
      },
    },
  });
})();
