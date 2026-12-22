// Reads the page the way a person would: visible controls with every clue about their meaning, plus lists of records.
() => {
  const T = s => (s || '').replace(/\s+/g, ' ').trim();
  const visible = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0.05; };
  const own = e => { const c = e.cloneNode(true); c.querySelectorAll('input,select,textarea,button,ul,script,style').forEach(x => x.remove()); return T(c.textContent); };
  const modal = [...document.querySelectorAll('[role=dialog],[aria-modal=true],dialog[open]')].filter(visible).pop();
  let n = 0; const ref = e => { if (!e.dataset.opsRef) e.dataset.opsRef = 'e' + (window.__opsN = (window.__opsN || 0) + 1); return e.dataset.opsRef; };
  const css = e => e.id && !/["\\]/.test(e.id) ? `[id="${e.id}"]` : e.name ? `${e.tagName.toLowerCase()}[name="${e.name}"]` : '';
  const labels = e => { const out = [];
    const by = e.getAttribute('aria-labelledby');
    if (by) out.push(T(by.split(/\s+/).map(i => document.getElementById(i)?.textContent || '').join(' ')));
    if (e.getAttribute('aria-label')) out.push(T(e.getAttribute('aria-label')));
    if (e.labels) for (const l of e.labels) out.push(own(l));
    if (e.placeholder) out.push(T(e.placeholder));
    if (!out.some(Boolean)) { let p = e; for (let i = 0; i < 3 && p; i++) { let s = p.previousElementSibling;
        if (s && !s.querySelector('input,select,textarea') && !/^(INPUT|SELECT|TEXTAREA|SCRIPT)$/.test(s.tagName) && T(s.textContent)) { out.push(T(s.textContent)); break; }
        if (p.parentElement && p.parentElement.querySelectorAll('input:not([type=hidden]),select,textarea,[role=combobox]').length > 1) break;
        p = p.parentElement; } }
    if (e.tagName === 'SELECT' && !out.some(Boolean) && e.options[0] && !e.options[0].value) out.push(T(e.options[0].textContent));
    return [...new Set(out.map(x => x.replace(/\s*\*\s*$/, '')).filter(Boolean))]; };
  const context = e => { let p = e.parentElement; for (let i = 0; i < 3 && p; i++, p = p.parentElement) {
      if (p.querySelectorAll('input:not([type=hidden]),select,textarea,[role=combobox]').length > 1) break; var last = p; }
    return last ? T(last.textContent).slice(0, 200) : ''; };
  const fields = [], radios = {};
  for (const e of document.querySelectorAll('input,select,textarea,[role=combobox]')) {
    if (/^(hidden|submit|button|reset|image|file|checkbox)$/.test(e.type) && e.getAttribute('role') !== 'combobox') continue;
    const v = visible(e), base = { ref: ref(e), selector: css(e), name: e.name || '', visible: v && !e.disabled, form: e.form ? ref(e.form) : '', in_dialog: !!(modal && modal.contains(e)) };
    if (e.type === 'radio') { const k = base.form + '|' + e.name; if (!radios[k]) { const fs = e.closest('fieldset,[role=radiogroup]');
        radios[k] = { ...base, selector: `input[name="${e.name}"]`, type: 'radio', labels: [T(fs?.querySelector('legend')?.textContent || fs?.getAttribute('aria-label') || '').replace(/\s*\*\s*$/, '')].filter(Boolean), options: [], value: '', required: e.required, context: '' }; fields.push(radios[k]); }
      const g = radios[k]; g.visible = g.visible || v; g.options.push(T(e.labels?.[0]?.textContent) || e.value); if (e.checked) g.value = T(e.labels?.[0]?.textContent) || e.value; continue; }
    if (e.getAttribute('role') === 'combobox' && e.tagName !== 'INPUT') { const w = e.parentElement, lb = w.querySelector('[role=listbox]');
      const hid = w.querySelector('input[type=hidden]');
      fields.push({ ...base, name: hid?.name || '', type: 'combobox', labels: labels(e), options: lb ? [...lb.querySelectorAll('[role=option]')].map(o => T(o.textContent)) : [], value: hid ? hid.value : T(e.textContent), required: true, context: context(e) }); continue; }
    fields.push({ ...base, type: e.tagName === 'SELECT' ? 'select' : e.tagName === 'TEXTAREA' ? 'textarea' : (e.type || 'text'), labels: labels(e),
      options: e.tagName === 'SELECT' ? [...e.options].filter(o => o.value !== '').map(o => T(o.textContent)) : [], value: e.tagName === 'SELECT' ? (e.value ? T(e.selectedOptions[0]?.textContent) : '') : e.value, required: e.required, context: context(e) });
  }
  const buttons = [...document.querySelectorAll('button,a[href],[role=button],input[type=submit],input[type=button]')].filter(e => e.getAttribute('role') !== 'combobox').map(e => ({
    ref: ref(e), selector: css(e), tag: e.tagName === 'A' ? 'link' : 'button', type: e.tagName === 'A' ? '' : (e.type || 'button'), text: T(e.getAttribute('aria-label') || e.textContent || e.value),
    href: e.tagName === 'A' ? e.href : '', visible: visible(e) && !e.disabled, form: e.form ? ref(e.form) : '', expandable: e.getAttribute('aria-expanded') === 'false', in_dialog: !!(modal && modal.contains(e)) }));
  const groups = [];
  for (const t of document.querySelectorAll('table')) { if (!visible(t)) continue; const rows = [...t.rows], h = [...(t.tHead?.rows[0] || rows[0] || { cells: [] }).cells].map(c => T(c.textContent));
    groups.push(rows.filter(r => r.parentElement.tagName !== 'THEAD' && r.cells[0]?.tagName !== 'TH').map(r => [...r.cells].map((c, i) => [h[i] || '', T(c.textContent)]))); }
  const dls = [...document.querySelectorAll('dl')].filter(visible); if (dls.length) groups.push(dls.map(d => [...d.querySelectorAll('dt')].map(t => [T(t.textContent), T(t.nextElementSibling?.textContent)])));
  if (!groups.length) { const m = new Map(); for (const e of document.querySelectorAll('main *')) { const c = e.children;
      if (c.length === 2 && !c[0].children.length && !c[1].children.length && !/^(BUTTON|A|INPUT|SELECT|TEXTAREA|LABEL)$/.test(c[0].tagName + '') && !/^(BUTTON|A|INPUT|SELECT|TEXTAREA)$/.test(c[1].tagName) && visible(e) && !e.closest('form')) {
        const p = e.parentElement; if (!m.has(p)) m.set(p, []); m.get(p).push([T(c[0].textContent), T(c[1].textContent)]); } }
    const rows = [...m.values()].filter(x => x.length > 1); if (rows.length) groups.push(rows); }
  const alerts = [...document.querySelectorAll('[role=alert],[role=status]')].filter(visible).map(e => ({ role: e.getAttribute('role'), text: T(e.textContent) }));
  return { url: location.href, title: T(document.querySelector('h1')?.textContent) || document.title, fields, buttons, records: groups.sort((a, b) => b.length - a.length)[0] || [], alerts,
    dialog: modal ? T((modal.querySelector('h1,h2,h3') || modal).textContent).slice(0, 120) : '', text: T((m => m && visible(m) ? m.innerText : '')(document.querySelector('main') || document.body)).slice(0, 6000) };
}
