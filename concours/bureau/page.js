/* Lecture et remplissage des champs. Exécuté dans un monde isolé : les scripts du site ne voient pas ce code. */
(function () {
  const racines = [];
  (function parcourir(r) {
    racines.push(r);
    r.querySelectorAll('*').forEach(e => { if (e.shadowRoot) parcourir(e.shadowRoot); });
  })(document);
  const tous = s => racines.flatMap(r => [...r.querySelectorAll(s)]);
  const net = t => (t || '').replace(/\s+/g, ' ').trim().slice(0, 300);

  function visible(e) {
    // une case ou un bouton radio est souvent remplacé par son étiquette dessinée
    const cibles = (e.type === 'checkbox' || e.type === 'radio') ? [e, ...(e.labels || [])] : [e];
    return cibles.some(c => {
      const b = c.getBoundingClientRect(), x = b.left + scrollX, y = b.top + scrollY;
      if (b.width < 4 || b.height < 4 || x + b.width < 0 || y + b.height < 0) return false;
      for (let p = c; p && p.nodeType === 1; p = p.parentElement || (p.getRootNode() || {}).host) {
        const s = getComputedStyle(p);
        if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity) < 0.05) return false;
        if (p.getAttribute('aria-hidden') === 'true') return false;
      }
      return true;
    });
  }
  function libelle(e) {
    const r = e.getRootNode();
    const l = [...(e.labels || [])].map(x => x.innerText).join(' ');
    if (net(l)) return net(l);
    if (net(e.getAttribute('aria-label'))) return net(e.getAttribute('aria-label'));
    const ids = (e.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean);
    return net(ids.map(i => (r.getElementById ? r.getElementById(i) : null)).filter(Boolean).map(x => x.innerText).join(' '));
  }
  function groupe(e) {
    const f = e.closest('fieldset,[role=radiogroup],[role=group]');
    if (!f) return '';
    const g = f.querySelector('legend');
    return net(g ? g.innerText : f.getAttribute('aria-label'));
  }
  const api = window.__chancelio = window.__chancelio || {};
  api.lire = function () {
    api.elements = tous('input,select,textarea');
    const radios = {};
    const champs = [];
    api.elements.forEach((e, i) => {
      const type = (e.type || 'text').toLowerCase();
      const c = {
        index: i, nom: e.name || '', identifiant: e.id || '', type: type, libelle: libelle(e),
        placeholder: net(e.placeholder), autocomplete: e.getAttribute('autocomplete') || '',
        requis: e.required || e.getAttribute('aria-required') === 'true', visible: visible(e),
        modifiable: !e.disabled && !e.readOnly, valeur: type === 'password' ? '' : String(e.value || '').slice(0, 300),
        coche: !!e.checked, longueur_max: e.maxLength > 0 ? e.maxLength : 0, options: []
      };
      if (e.tagName === 'SELECT') {
        c.options = [...e.options].map(o => [o.value, net(o.text)]).slice(0, 400);
        const defaut = Math.max(0, [...e.options].findIndex(o => o.defaultSelected));
        c.touche = e.selectedIndex !== defaut;
      }
      if (type === 'radio') {
        const cle = (e.form ? [...document.forms].indexOf(e.form) : -1) + '|' + (e.name || i);
        const option = [String(i), c.libelle || e.value];
        if (radios[cle]) {
          radios[cle].options.push(option);
          radios[cle].touche = radios[cle].touche || e.checked;
          radios[cle].visible = radios[cle].visible || c.visible;
          return;
        }
        c.options = [option]; c.libelle = groupe(e); c.touche = e.checked; c.valeur = '';
        radios[cle] = c;
      }
      champs.push(c);
    });
    const captcha = tous('iframe[src*="captcha" i],iframe[src*="challenges.cloudflare.com"],.g-recaptcha,.h-captcha,.cf-turnstile')
      .some(e => { const b = e.getBoundingClientRect(); return b.width > 60 && b.height > 30; });
    return JSON.stringify({ champs: champs, captcha: captcha, texte: (document.body ? document.body.innerText : '').slice(0, 60000) });
  };
  api.appliquer = function (ordres) {
    const faits = [];
    const signaler = (e, noms) => noms.forEach(n => e.dispatchEvent(new Event(n, { bubbles: true, composed: true })));
    ordres.forEach(o => {
      let e = api.elements[o.index];
      if (!e || !e.isConnected) { faits.push([o.index, false]); return; }
      if (o.action === 'decocher') {
        if (e.checked) e.click();
        faits.push([o.index, !e.checked]);
        return;
      }
      if (e.type === 'radio') {
        const r = api.elements[Number(o.valeur)];
        if (!r.checked) r.click();
        faits.push([o.index, r.checked]);
        return;
      }
      e.focus({ preventScroll: true });
      const proto = e.tagName === 'SELECT' ? HTMLSelectElement : e.tagName === 'TEXTAREA' ? HTMLTextAreaElement : HTMLInputElement;
      Object.getOwnPropertyDescriptor(proto.prototype, 'value').set.call(e, o.valeur);
      signaler(e, ['input', 'change']);
      e.blur();
      const ok = e.value === o.valeur || e.value.replace(/\D/g, '') === o.valeur.replace(/\D/g, '') && /\d{4}/.test(o.valeur);
      faits.push([o.index, ok]);
      if (ok) e.style.outline = '2px solid #1FA97A';
    });
    return JSON.stringify(faits);
  };
  api.montrer = function (i) {
    const e = api.elements && api.elements[i];
    if (!e || !e.isConnected) return;
    e.scrollIntoView({ block: 'center', behavior: 'smooth' });
    const c = (e.type === 'checkbox' || e.type === 'radio') && e.labels && e.labels[0] ? e.labels[0] : e;
    c.style.outline = '3px solid #E0912F';
    setTimeout(() => { c.style.outline = ''; }, 2500);
    e.focus({ preventScroll: true });
  };
})();
