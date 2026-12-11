// Graphical reports (Chart.js). Colours are read from the active theme's CSS variables.
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
let charts = [], DATA = null;

function theme() {
  Chart.defaults.font.family = "'Figtree', system-ui, sans-serif";
  Chart.defaults.color = css('--muted');
  Chart.defaults.borderColor = css('--line');
  return { primary: css('--primary'), accent: css('--accent'), bad: css('--bad'), info: css('--info'),
           good: css('--good'), text: css('--text'), surface: css('--surface'), tint: css('--tint') };
}

function showEmpty(canvas) {
  const p = document.createElement('p');
  p.className = 'text-muted text-center pt-5';
  p.textContent = 'No data yet. Add a monthly record to see this chart.';
  canvas.replaceWith(p);
}

function make(id, cfg) {
  const el = document.getElementById(id);
  if (el) charts.push(new Chart(el, cfg));
}

function renderAll() {
  charts.forEach(c => c.destroy()); charts = [];
  const t = theme();
  const d = DATA;

  if (d && document.getElementById('unitsChart')) {
    const col = { HIGH: t.bad, RISING: t.accent, DROP: t.info, NORMAL: t.primary };
    make('unitsChart', { type: 'bar',
      data: { labels: d.labels, datasets: [{ label: 'Units (kWh)', data: d.units,
        backgroundColor: d.status.map(s => col[s] || t.primary), borderRadius: 8, borderSkipped: false }] },
      options: { responsive: true, maintainAspectRatio: false,
        plugins: { legend: { display: false },
          tooltip: { callbacks: { afterLabel: c => 'Status: ' + d.status[c.dataIndex] } } },
        scales: { y: { beginAtZero: true, title: { display: true, text: 'Units (kWh)' } } } } });
  }
  if (d && document.getElementById('billChart')) {
    make('billChart', { type: 'line',
      data: { labels: d.labels, datasets: [{ label: 'Estimated bill (Rs)', data: d.bills, borderColor: t.primary,
        backgroundColor: t.primary + '1A', fill: true, tension: .35, pointRadius: 5,
        pointBackgroundColor: t.accent, pointBorderColor: t.text, pointBorderWidth: 1.5 }] },
      options: { responsive: true, maintainAspectRatio: false,
        scales: { y: { beginAtZero: true, title: { display: true, text: 'Rupees' } } } } });
  }
  if (d && document.getElementById('slabChart')) {
    make('slabChart', { type: 'doughnut',
      data: { labels: d.latest_slabs.map(s => 'Slab ' + s.label + ' units'),
        datasets: [{ data: d.latest_slabs.map(s => s.amount),
          backgroundColor: [t.primary, t.accent, t.bad, t.good, t.info], borderColor: t.surface, borderWidth: 3 }] },
      options: { responsive: true, maintainAspectRatio: false,
        plugins: { legend: { position: 'bottom' },
          tooltip: { callbacks: { label: c => c.label + ': Rs ' + c.parsed.toFixed(2) } } } } });
  }
  const cmp = window.COMPARE_DATA;
  if (cmp && document.getElementById('compareChart')) {
    make('compareChart', { type: 'bar',
      data: { labels: ['Units (kWh)', 'Estimated bill (Rs)'], datasets: [
        { label: cmp.a.label, data: [cmp.a.units, cmp.a.bill], backgroundColor: t.accent, borderRadius: 8 },
        { label: cmp.b.label, data: [cmp.b.units, cmp.b.bill], backgroundColor: t.primary, borderRadius: 8 }] },
      options: { responsive: true, maintainAspectRatio: false, scales: { y: { beginAtZero: true } } } });
  }
}

document.addEventListener('DOMContentLoaded', async () => {
  if (document.querySelector('[data-chart]')) {
    DATA = await (await fetch('/api/chart-data')).json();
    ['unitsChart', 'billChart', 'slabChart'].forEach(id => {
      const el = document.getElementById(id);
      if (el && ((id === 'slabChart' && !DATA.latest_slabs.length) || !DATA.labels.length)) showEmpty(el);
    });
  }
  renderAll();
});
document.addEventListener('themechange', renderAll);
