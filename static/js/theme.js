// Theme switcher: remembers the choice and tells the charts to recolour.
(function () {
  var THEMES = ['volt', 'lagoon', 'forest', 'midnight'];
  function apply(t, announce) {
    if (THEMES.indexOf(t) < 0) t = 'volt';
    document.documentElement.setAttribute('data-theme', t);
    document.documentElement.setAttribute('data-bs-theme', t === 'midnight' ? 'dark' : 'light');
    document.querySelectorAll('[data-theme-pick]').forEach(function (b) {
      b.setAttribute('aria-pressed', String(b.dataset.themePick === t));
    });
    if (announce) document.dispatchEvent(new CustomEvent('themechange'));
  }
  var saved = null;
  try { saved = localStorage.getItem('energy-theme'); } catch (e) {}
  apply(saved || 'volt', false);
  document.addEventListener('DOMContentLoaded', function () {
    apply(document.documentElement.getAttribute('data-theme'), false);
    document.querySelectorAll('[data-theme-pick]').forEach(function (b) {
      b.addEventListener('click', function () {
        try { localStorage.setItem('energy-theme', b.dataset.themePick); } catch (e) {}
        apply(b.dataset.themePick, true);
      });
    });
  });
})();
