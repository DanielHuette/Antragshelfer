(function () {
  function ohneStartseite(adresse) {
    return adresse.origin + adresse.pathname.replace(/index\.html$/, '');
  }

  function start() {
    document.querySelectorAll('[data-menue]').forEach(function (mm) {
      var knopf = mm.querySelector('.mm-knopf');
      var liste = mm.querySelector('.mm-liste');
      var zu;
      function setzen(offen) {
        clearTimeout(zu);
        mm.classList.toggle('offen', offen);
        knopf.setAttribute('aria-expanded', offen ? 'true' : 'false');
      }
      function istOffen() { return mm.classList.contains('offen'); }
      knopf.addEventListener('click', function () { setzen(!istOffen() || mm.dataset.maus === '1'); mm.dataset.maus = ''; });
      mm.addEventListener('pointerenter', function (e) {
        if (e.pointerType !== 'mouse') return;
        mm.dataset.maus = '1';
        setzen(true);
        setTimeout(function () { mm.dataset.maus = ''; }, 400);
      });
      mm.addEventListener('pointerleave', function (e) {
        if (e.pointerType !== 'mouse') return;
        zu = setTimeout(function () { setzen(false); }, 280);
      });
      liste.addEventListener('click', function (e) { if (e.target.closest('a')) setzen(false); });
      document.addEventListener('pointerdown', function (e) { if (istOffen() && !mm.contains(e.target)) setzen(false); });
      mm.addEventListener('focusout', function (e) { if (istOffen() && !mm.contains(e.relatedTarget)) zu = setTimeout(function () { setzen(false); }, 120); });
      mm.addEventListener('focusin', function () { clearTimeout(zu); });
      document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' && istOffen()) { setzen(false); knopf.focus(); }
      });
      window.addEventListener('scroll', function () { if (istOffen() && mm.dataset.maus !== '1' && !mm.matches(':hover') && !mm.contains(document.activeElement)) setzen(false); }, { passive: true });

      var ziele = [];
      liste.querySelectorAll('a[href]').forEach(function (a) {
        var ziel = new URL(a.getAttribute('href'), location.href);
        if (ohneStartseite(ziel) !== ohneStartseite(location)) return;
        if (!ziel.hash) { a.setAttribute('aria-current', 'page'); return; }
        var z = document.getElementById(decodeURIComponent(ziel.hash.slice(1)));
        if (z) ziele.push({ a: a, z: z });
      });
      if (!ziele.length) return;
      function marke() {
        var mitte = window.innerHeight * 0.4, treffer = null;
        ziele.forEach(function (t) { if (t.z.getClientRects().length && t.z.getBoundingClientRect().top <= mitte) treffer = t; });
        ziele.forEach(function (t) { if (t === treffer) t.a.setAttribute('aria-current', 'true'); else t.a.removeAttribute('aria-current'); });
      }
      var wartet = false;
      window.addEventListener('scroll', function () {
        if (wartet) return;
        wartet = true;
        requestAnimationFrame(function () { wartet = false; marke(); });
      }, { passive: true });
      if ('requestIdleCallback' in window) requestIdleCallback(marke, { timeout: 1500 });
      else setTimeout(marke, 200);
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
