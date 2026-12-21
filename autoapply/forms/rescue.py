"""Claude as a fallback when the normal filler is stuck: it only POINTS at an element on the page.

Never decides an answer: values still come from the plan (your approved Q/A answers).
  - find_field_control: the filler could not reach a field -> Claude names which text box / list on the page
    is that field; the pipeline types the planned answer into it and checks it.
  - find_next_button: no Next button was recognised -> Claude names the button that continues the form.
    Anything that could submit, apply, sign in, delete or withdraw is refused in code, whatever Claude says.
"""

from __future__ import annotations

import re

from .. import ai

_JS_CONTROLS = """() => {
  const vis = (e) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
                       return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  document.querySelectorAll('[data-aa-rescue]').forEach(e => e.removeAttribute('data-aa-rescue'));
  const out = [];
  [...document.querySelectorAll('input, select, textarea')].forEach(e => {
    if (!vis(e) || ['hidden','password','file','submit','button','radio','checkbox'].includes(e.type)) return;
    const i = out.length; e.setAttribute('data-aa-rescue', String(i));
    const lab = (e.labels && e.labels[0] ? e.labels[0].innerText : '') || e.getAttribute('aria-label') || '';
    let near = ''; let p = e.parentElement;
    for (let k = 0; k < 3 && p && !near; k++, p = p.parentElement) near = (p.innerText || '').trim().slice(0, 100);
    out.push({i, tag: e.tagName.toLowerCase(), type: e.type || '', label: lab.trim().slice(0, 100), near,
              name: e.name || '', placeholder: e.placeholder || '', filled: !!e.value,
              options: e.tagName === 'SELECT' ? [...e.options].map(o => o.text.trim()).slice(0, 40) : []});
  });
  return out;
}"""

_JS_BUTTONS = """() => {
  const vis = (e) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
                       return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  document.querySelectorAll('[data-aa-rescue-btn]').forEach(e => e.removeAttribute('data-aa-rescue-btn'));
  const out = [];
  [...document.querySelectorAll('button, [role=button], input[type=submit], input[type=button], a[href]')].forEach(e => {
    if (!vis(e) || e.disabled) return;
    const text = (e.innerText || e.value || e.getAttribute('aria-label') || '').replace(/\\s+/g, ' ').trim().slice(0, 60);
    if (!text) return;
    const i = out.length; e.setAttribute('data-aa-rescue-btn', String(i)); out.push({i, text});
  });
  return out.slice(0, 40);
}"""

_NEXT_OK = re.compile(r"^(save (and|&) )?(continue|next|proceed)|^continue|^next", re.I)
_NEXT_NO = re.compile(r"submit|apply|send|finish|complete|sign|log ?in|register|create|delete|withdraw|cancel|back|previous|"
                      r"discard|remove|decline|reject|search|subscribe|share|upload|download", re.I)
_TEXT_TYPES = {"text", "long text", "number", "date", "dropdown", "text (autocomplete)"}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def next_text_ok(text: str) -> bool:
    return bool(_NEXT_OK.search(text.strip())) and not _NEXT_NO.search(text)


def find_field_control(page, model: str, item):
    """The element Claude says is this field (a locator), or None."""
    f = item.field
    if f.type not in _TEXT_TYPES or f.combobox:
        return None
    controls = page.evaluate(_JS_CONTROLS)
    if not controls:
        return None
    pick = ai.pick_index(model, f'The form field labelled "{f.label}"' + (f" (required)" if f.required else ""),
                         [f"{c['tag']}/{c['type']} label={c['label']!r} near={c['near']!r} name={c['name']!r} "
                          f"placeholder={c['placeholder']!r}" + (f" options={c['options']}" if c["options"] else "")
                          + (" [already filled]" if c["filled"] else "") for c in controls])
    if pick is None or not (0 <= pick < len(controls)):
        return None
    c = controls[pick]
    if c["filled"] and f.type != "dropdown":
        return None                                   # never type over something already there
    return page.locator(f'[data-aa-rescue="{c["i"]}"]').first, c


def fill_via_rescue(page, model: str, item) -> bool:
    """Fill the field Claude pointed at with the planned answer, then confirm it shows. True when it worked."""
    found = find_field_control(page, model, item)
    if not found:
        return False
    el, c = found
    want = item.picks[0] if item.picks else str(item.value)
    if c["tag"] == "select":
        el.select_option(label=want)
        got = el.evaluate("e => e.options[e.selectedIndex] ? e.options[e.selectedIndex].text : ''")
    else:
        el.fill(want)
        try:
            el.blur()
        except Exception:
            pass
        got = el.input_value()
    return _norm(got) == _norm(want) or (len(_norm(want)) > 3 and _norm(want) in _norm(got))


def find_next_button(page, model: str):
    """A locator for the button that continues the form, or None. Refuses anything that could submit."""
    buttons = page.evaluate(_JS_BUTTONS)
    safe = [b for b in buttons if next_text_ok(b["text"])]
    if not safe:
        return None
    if len(safe) == 1:
        pick = 0                                       # one safe candidate: no need to ask
    else:
        pick = ai.pick_index(model, "The button that moves to the NEXT PAGE of this job application form "
                                    "(not submit, not back)", [b["text"] for b in safe])
        if pick is None or not (0 <= pick < len(safe)):
            return None
    return page.locator(f'[data-aa-rescue-btn="{safe[pick]["i"]}"]').first
