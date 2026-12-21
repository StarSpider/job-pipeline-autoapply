// Runs inside the page. Finds every form control, works out its label, type,
// options and whether it is required, and tags it with data-aa-uid so Python
// can act on it. Returned to Python as a list of fields.
() => {
  // Forget tags from an earlier page of the same form (multi-page forms keep old pages hidden in the DOM).
  document.querySelectorAll('[data-aa-uid]').forEach((e) => { e.removeAttribute('data-aa-uid'); e.removeAttribute('data-aa-opt'); });
  const txt = (n) => (n?.innerText ?? n?.textContent ?? '').replace(/\s+/g, ' ').trim();
  const visible = (el) => !!(el && el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden');
  const controlsSel = 'input, select, textarea, [role="combobox"], [contenteditable="true"], button[aria-haspopup="listbox"]';

  // Pick the form with the most controls; fall back to the page.
  const forms = [...document.querySelectorAll('form')];
  let scope = document.body;
  let best = 0;
  for (const f of forms) {
    const n = f.querySelectorAll(controlsSel).length;
    if (n > best) { best = n; scope = f; }
  }

  // A file input labelled only by its button ("Attach", "Upload") takes its group's name ("Resume/CV").
  const GENERIC_FILE = /^\s*(attach|attach file|upload|upload file|choose file|browse|drop files? here|file|select file)?\s*[*:]?\s*$/i;
  const labelFor = (el) => {
    const raw = labelFor0(el);
    if (el.type !== 'file' || !GENERIC_FILE.test(raw || '')) return raw;
    const grp = el.closest('[role="group"][aria-labelledby], fieldset, [aria-labelledby]');
    if (grp) {
      const ids = grp.getAttribute('aria-labelledby');
      const t = ids ? ids.split(/\s+/).map((id) => txt(document.getElementById(id))).join(' ').trim()
                    : txt(grp.querySelector('legend'));
      if (t && !GENERIC_FILE.test(t)) return t;
    }
    const near = nearbyLabel(el);
    return near && !GENERIC_FILE.test(near) ? near : raw;
  };
  const labelFor0 = (el) => {
    const ids = el.getAttribute('aria-labelledby');
    if (ids) {
      const t = ids.split(/\s+/).map((id) => txt(document.getElementById(id))).join(' ').trim();
      if (t) return t;
    }
    if (el.id) {
      const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (l && txt(l)) return txt(l);
    }
    const wrap = el.closest('label');
    if (wrap && txt(wrap)) return txt(wrap);
    if (el.getAttribute('aria-label')) return el.getAttribute('aria-label').trim();
    return nearbyLabel(el);
  };

  // Closest label-like text before the control inside its field container.
  // Text written directly inside a block, before its controls: <div>Are you 18?<div>(Yes)(No)</div></div>
  const directText = (a, el) => {
    let s = '';
    for (const n of a.childNodes) {
      if (n.nodeType === Node.ELEMENT_NODE && (n.contains(el) || n.querySelector(controlsSel))) break;
      if (n.nodeType === Node.TEXT_NODE) s += n.textContent;
    }
    return s.replace(/\s+/g, ' ').trim();
  };
  const nearbyLabel = (el, exclude = []) => {
    let a = el.parentElement;
    for (let depth = 0; a && depth < 6; depth++, a = a.parentElement) {
      const own = directText(a, el);
      if (own.length > 1 && own.length < 300) return own;
      const cands = [...a.querySelectorAll('label, legend, h3, h4, h5, [class*="label" i], [class*="question" i], [class*="title" i], p, span, div')]
        .filter((c) => !c.contains(el) && !c.querySelector(controlsSel) && !exclude.some((x) => x === c || x.contains(c) || c.contains(x)))
        .filter((c) => el.compareDocumentPosition(c) & Node.DOCUMENT_POSITION_PRECEDING)
        .filter((c) => txt(c).length > 1 && txt(c).length < 300);
      if (cands.length) return txt(cands[cands.length - 1]);
    }
    return el.getAttribute('placeholder') || el.getAttribute('name') || '';
  };

  // Text that belongs to this one control (a checkbox's own sentence, e.g. "I agree to the terms").
  const ownText = (el) => {
    let a = el.parentElement;
    for (let d = 0; a && d < 4; d++, a = a.parentElement) {
      if (a.querySelectorAll(controlsSel).length > 1) break;
      const t = txt(a);
      if (t.length > 1 && t.length < 400) return t;
    }
    return '';
  };

  // "Base", "Variable", "RSU"... are parts of one question ("Current Compensation Details"): name them after it.
  const SUBPART = /^(base|base salary|fixed|variable|bonus|rsu|rsus|esop|esops|equity|stock|joining bonus|other|others|total|in lpa|lpa|currency|amount)$/i;
  const withParent = (el, label) => {
    if (!SUBPART.test((label || '').replace(/[*:]/g, '').trim())) return label;
    for (let a = el.parentElement, d = 0; a && d < 6; a = a.parentElement, d++) {
      const ctrls = [...a.querySelectorAll(controlsSel)];
      if (ctrls.length < 2) continue;
      // the question text: label-like text inside this block, before its first control, not itself a part name
      const head = [...a.querySelectorAll('label, legend, h3, h4, h5, p, span, div, [class*="label" i], [class*="question" i]')]
        .filter((c) => !c.querySelector(controlsSel) && (ctrls[0].compareDocumentPosition(c) & Node.DOCUMENT_POSITION_PRECEDING))
        .map((c) => txt(c)).filter((s) => s.length > 3 && s.length < 300 && !SUBPART.test(s.replace(/[*:]/g, '').trim()));
      if (head.length) return `${head[0]} - ${label}`;
      const q = nearbyLabel(a);
      if (q && !SUBPART.test(q.replace(/[*:]/g, '').trim()) && q !== label) return `${q} - ${label}`;
      break;
    }
    return label;
  };

  const isRequired = (el, label) =>
    el.required || el.getAttribute('aria-required') === 'true' || /[*✱]\s*$|[*✱]\s|\(required\)/i.test(label || '');

  const groupOf = (el) => {
    for (let a = el.parentElement, d = 0; a && d < 10; a = a.parentElement, d++) {
      const h = a.querySelector(':scope > h3, :scope > h4, :scope > legend, :scope > [role="heading"], :scope > [data-automation-id*="Title" i]');
      const t = h ? txt(h) : '';
      if (/^(work experience|experience|education)\s*\d+/i.test(t)) return t;
    }
    return '';
  };
  const inHiddenSection = (el) => {
    for (let a = el.parentElement; a && a !== document.body; a = a.parentElement)
      if (getComputedStyle(a).display === 'none') return true;
    return false;
  };
  const fields = [];
  let n = 0;
  const groups = new Map();

  for (const el of scope.querySelectorAll(controlsSel)) {
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    if (tag === 'input' && ['hidden', 'submit', 'button', 'reset', 'image', 'search'].includes(type)) continue;
    if (el.closest('[aria-hidden="true"]') && type !== 'file') continue;
    if (inHiddenSection(el)) continue;      // e.g. an earlier step of a multi-page form
    if (el.disabled) continue;
    // Workday-style dropdown: a button that opens a list. Only inside a labelled form field, never the page header.
    if (tag === 'button' && !el.closest('[data-automation-id^="formField"], [data-fkit-id], fieldset, label, [role="group"]')) continue;

    if (type === 'radio' || type === 'checkbox') {
      const own = (el.id && document.querySelector(`label[for="${CSS.escape(el.id)}"]`)) || el.closest('label');
      if (!visible(el) && !visible(own) && !visible(el.parentElement)) continue;
      const fs = el.closest('fieldset, [role="radiogroup"], [role="group"]');
      const key = (el.name ? `${type}:${el.name}` : null) || (fs ? fs : el);
      if (!groups.has(key)) groups.set(key, { type, inputs: [], fs });
      groups.get(key).inputs.push({ el, own });
      continue;
    }

    if (type !== 'file' && !visible(el)) continue;
    // react-select style: the real input sits inside a combobox wrapper
    if (tag === 'input' && el.closest('[role="combobox"]') && el.closest('[role="combobox"]') !== el) continue;

    const uid = `f${n++}`;
    el.setAttribute('data-aa-uid', uid);
    const label = withParent(el, labelFor(el));
    let kind = 'text';
    let options = [];
    if (tag === 'select') {
      kind = el.multiple ? 'multi-select' : 'dropdown';
      options = [...el.options]
        .filter((o) => o.value !== '' && !/^(select|choose|please select|--)/i.test(o.text.trim()))
        .map((o) => o.text.trim());
    } else if (tag === 'textarea' || el.getAttribute('contenteditable') === 'true') kind = 'long text';
    else if (el.getAttribute('role') === 'combobox' || el.getAttribute('aria-autocomplete') === 'list') kind = 'combobox';
    else if (tag === 'button') kind = 'combobox';
    else if (type === 'file') kind = 'file';
    else if (type === 'number') kind = 'number';
    else if (type === 'date') kind = 'date';
    fields.push({
      uid, label, type: kind, options, required: isRequired(el, label), group: groupOf(el),
      value: tag === 'select' ? (el.selectedOptions[0] && el.value ? el.selectedOptions[0].text.trim() : '') : (tag === 'button' ? (/^\s*(select one|select|choose)?\s*$/i.test(txt(el)) ? '' : txt(el)) : (type === 'file' ? '' : (el.value || ''))),
      maxLength: el.maxLength > 0 ? el.maxLength : null,
      accept: el.getAttribute('accept') || '',
    });
  }

  for (const g of groups.values()) {
    const uid = `f${n++}`;
    const opts = g.inputs.map(({ el, own }) => {
      let t = own ? txt(own) : '';
      if (!t) t = txt(el.nextElementSibling);
      if (!t && g.inputs.length === 1) t = ownText(el);
      if (!t) t = /^(on|true|1|yes)$/i.test(el.value || '') ? '' : (el.value || '');
      el.setAttribute('data-aa-uid', uid);
      el.setAttribute('data-aa-opt', t);
      return t;
    });
    const first = g.inputs[0].el;
    let label = '';
    if (g.fs) {
      const lg = g.fs.querySelector('legend') ||
        (g.fs.getAttribute('aria-labelledby') && document.getElementById(g.fs.getAttribute('aria-labelledby')));
      label = txt(lg) || g.fs.getAttribute('aria-label') || '';
    }
    let kind = g.type === 'radio' ? 'radio' : 'checkbox';
    if (g.type === 'checkbox' && g.inputs.length === 1) {
      kind = 'checkbox (single)';
      if (!label) label = opts[0] || ownText(first) || nearbyLabel(first, []);
    }
    if (!label) label = nearbyLabel(first, g.inputs.map((i) => i.own).filter(Boolean));
    fields.push({
      uid, label, type: kind, options: kind === 'checkbox (single)' ? ['Yes', 'No'] : opts, group: groupOf(first),
      value: g.inputs.filter(({ el }) => el.checked).map(({ el }) => el.getAttribute('data-aa-opt')).join(' | '),
      required: g.inputs.some(({ el }) => el.required || el.getAttribute('aria-required') === 'true') || /\*/.test(label),
    });
  }

  // Yes/No button groups (Ashby-style)
  for (const box of scope.querySelectorAll('[class*="yesno" i], [class*="boolean" i], [class*="_option" i]')) {
    const btns = [...box.querySelectorAll(':scope > button, :scope > div > button')].filter(visible);
    if (btns.length < 2 || btns.length > 6 || box.querySelector('input,select,textarea')) continue;
    if (btns.some((b) => b.hasAttribute('data-aa-uid'))) continue;
    const uid = `f${n++}`;
    btns.forEach((b) => { b.setAttribute('data-aa-uid', uid); b.setAttribute('data-aa-opt', txt(b)); });
    const label = nearbyLabel(box);
    fields.push({ uid, label, type: 'buttons', options: btns.map(txt), required: /\*/.test(label) });
  }

  return fields.filter((f) => f.label || f.type === 'file');
}
