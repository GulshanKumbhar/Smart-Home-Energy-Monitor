// Sign-in page: tabs, show/hide password, strength meter, and the interactive bill dial.
(function () {
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // ---------- tabs ----------
  const copy = {
    login:    ['Welcome back', 'Sign in to see your usage and bills.', '/login'],
    register: ['Create your account', 'Your readings and tariff stay private to you.', '/register']
  };
  function setMode(mode, userInitiated) {
    $$('.tab').forEach(t => t.setAttribute('aria-selected', String(t.dataset.mode === mode)));
    $('#loginForm').hidden = mode !== 'login';
    $('#registerForm').hidden = mode !== 'register';
    $('#authTitle').textContent = copy[mode][0];
    $('#authSub').textContent = copy[mode][1];
    if (userInitiated) {
      $('#flashArea').innerHTML = '';
      try { history.replaceState(null, '', copy[mode][2]); } catch (e) {}
    }
    const first = $((mode === 'login' ? '#loginForm' : '#registerForm') + ' input:not([type=hidden])');
    if (userInitiated && first) first.focus();
  }
  $$('.tab').forEach(t => t.addEventListener('click', () => setMode(t.dataset.mode, true)));
  $$('[data-switch]').forEach(a => a.addEventListener('click', e => { e.preventDefault(); setMode(a.dataset.switch, true); }));

  // ---------- show / hide password ----------
  $$('.pw-toggle').forEach(btn => btn.addEventListener('click', () => {
    const inp = document.getElementById(btn.dataset.target);
    const show = inp.type === 'password';
    inp.type = show ? 'text' : 'password';
    btn.textContent = show ? 'Hide' : 'Show';
    btn.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
  }));

  // ---------- password strength + match ----------
  const pw = $('#r_password'), cf = $('#r_confirm');
  const labels = ['', 'Weak', 'Okay', 'Good', 'Strong'];
  function score(p) {
    if (!p) return 0;
    let s = 0;
    if (p.length >= 8) s++;
    if (/[a-z]/.test(p) && /[A-Z]/.test(p)) s++;
    if (/\d/.test(p) && /[A-Za-z]/.test(p)) s++;
    if (p.length >= 12 || /[^A-Za-z0-9]/.test(p)) s++;
    return Math.max(1, s);
  }
  function updateStrength() {
    const lv = score(pw.value);
    $('#strength').dataset.level = lv;
    $('#strengthLabel').textContent = labels[lv] ? ' Strength: ' + labels[lv] + '.' : '';
  }
  function updateMatch() {
    const m = $('#matchHelp');
    if (!cf.value) { m.innerHTML = '&nbsp;'; m.className = 'form-text'; return; }
    const ok = cf.value === pw.value;
    m.textContent = ok ? 'Passwords match.' : 'Passwords do not match yet.';
    m.className = 'form-text ' + (ok ? 'down' : 'up');
  }
  pw.addEventListener('input', () => { updateStrength(); updateMatch(); });
  cf.addEventListener('input', updateMatch);

  // ---------- interactive bill dial (sample tariff, same slab maths as the app) ----------
  const SLABS = [[0, 100, 4.71], [100, 300, 10.29], [300, 500, 14.55], [500, Infinity, 16.64]];
  const FIXED = 128, DUTY = 16, MAX = 600;
  const range = $('#unitsRange'), arc = $('#dialArc'), uTxt = $('#dialUnits'), bill = $('#dialBill'), note = $('#dialNote');
  const money = n => 'Rs ' + n.toLocaleString('en-IN', { minimumFractionDigits: 0, maximumFractionDigits: 0 });

  function estimate(u) {
    let e = 0;
    SLABS.forEach(([lo, hi, r]) => { e += Math.max(0, Math.min(u, hi) - lo) * r; });
    const fixed = u > 0 ? FIXED : 0;
    return (e + fixed) * (1 + DUTY / 100);
  }
  function nextRate(u) { return (SLABS.find(s => u < s[1]) || SLABS[SLABS.length - 1])[2]; }

  function draw(u) {
    arc.style.setProperty('--fill', (u / MAX * 100).toFixed(1));
    arc.setAttribute('class', 'gauge-fill settled s-' + (u <= 100 ? 'NORMAL' : u <= 300 ? 'RISING' : 'HIGH'));
    uTxt.textContent = Math.round(u);
    const b = estimate(u);
    bill.textContent = '\u2248 ' + money(b);
    note.textContent = u >= 600 ? 'Top slab: every extra unit costs Rs 16.64'
                     : 'Your next unit costs Rs ' + nextRate(u).toFixed(2);
    range.setAttribute('aria-valuetext', Math.round(u) + ' units, about ' + money(b));
  }
  function intro() {
    const target = +range.value;
    if (reduceMotion) { arc.classList.add('settled'); draw(target); return; }
    const t0 = performance.now(), dur = 1100;
    (function step(now) {
      const k = Math.min(1, (now - t0) / dur), e = 1 - Math.pow(1 - k, 3);
      draw(target * e);
      if (k < 1) requestAnimationFrame(step); else draw(target);
    })(t0);
  }
  range.addEventListener('input', () => draw(+range.value));
  intro();
})();
