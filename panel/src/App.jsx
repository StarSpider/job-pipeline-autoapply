import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';

const STEPS = ['Find jobs', 'Route', 'Score', 'Log in', 'Fill', 'Check', 'Submit'];
const STEP_ICON = { 'Find jobs': 'search', Route: 'signpost-split', Score: 'speedometer2', 'Log in': 'shield-lock',
  Fill: 'input-cursor-text', Check: 'clipboard-check', Submit: 'send' };
const RETRYABLE = new Set(['FAILED', 'SKIPPED', 'MANUAL APPLY', 'WAITING ON YOUR ANSWERS']);
const OUTCOMES = ['All', 'Awaiting', 'Assessment', 'Interview', 'Selected', 'Rejected', 'Offer'];
const MIN = { career_ops: 4.0, ats: 3.9, hm: 3.0 };

async function api(path, body) {
  const res = await fetch(path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: 'same-origin',
  });
  if (res.status === 401) throw Object.assign(new Error('login'), { login: true });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Error ${res.status}`);
  return data;
}

const Bi = ({ name, className = '' }) => <i className={`bi bi-${name} ${className}`} aria-hidden="true" />;

const HUES = [222, 262, 192, 152, 24, 330, 45];
function Avatar({ name, size = 'sm' }) {
  const s = (name || '?').trim();
  const h = HUES[[...s].reduce((a, c) => a + c.charCodeAt(0), 0) % HUES.length];
  return <span className={`aa-avatar aa-avatar-${size}`} style={{ '--h': h }}>{s[0]?.toUpperCase() || '?'}</span>;
}

// ------------------------------------------------------------------ light / dark / auto (Bootstrap colour modes)
function useTheme() {
  const [theme, setTheme] = useState(() => { try { return localStorage.getItem('aa-theme') || 'auto'; } catch { return 'auto'; } });
  useEffect(() => {
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const apply = () => document.documentElement.setAttribute('data-bs-theme',
      theme === 'auto' ? (mq.matches ? 'dark' : 'light') : theme);
    apply();
    try { localStorage.setItem('aa-theme', theme); } catch { /* private mode: not remembered */ }
    if (theme !== 'auto') return undefined;
    mq.addEventListener('change', apply);
    return () => mq.removeEventListener('change', apply);
  }, [theme]);
  return [theme, setTheme];
}

function ThemeSwitch({ theme, setTheme }) {
  return (
    <div className="btn-group btn-group-sm" role="group" aria-label="Appearance">
      {[['light', 'sun', 'Light'], ['dark', 'moon-stars', 'Dark'], ['auto', 'circle-half', 'Follow device']].map(([v, ic, lbl]) => (
        <button key={v} type="button" title={lbl} aria-label={lbl}
                className={`btn ${theme === v ? 'btn-secondary' : 'btn-outline-secondary'}`} onClick={() => setTheme(v)}>
          <Bi name={ic} />
        </button>
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ PIN screen
function Pin({ onDone }) {
  const [pin, setPin] = useState('');
  const [err, setErr] = useState('');
  const submit = async (e) => {
    e.preventDefault();
    setErr('');
    try { await api('/api/login', { pin }); onDone(); } catch (x) { setErr(x.login ? 'Wrong PIN' : x.message); setPin(''); }
  };
  return (
    <div className="aa-pin min-vh-100 d-flex align-items-center justify-content-center p-3">
      <div className="aa-glow aa-g1" /><div className="aa-glow aa-g2" />
      <form className="card aa-glass shadow-lg border-0 p-4 text-center" style={{ width: 360 }} onSubmit={submit}>
        <div className="aa-logo aa-logo-lg mx-auto mb-3">AA</div>
        <h1 className="h4 fw-bold mb-1">AutoApply</h1>
        <p className="text-body-secondary small mb-4">Enter your PIN to open the control panel</p>
        <div className="input-group input-group-lg mb-3">
          <span className="input-group-text"><Bi name="lock" /></span>
          <input autoFocus inputMode="numeric" type="password" maxLength={8} value={pin} placeholder="••••"
                 className="form-control text-center aa-pin-input" aria-label="PIN"
                 onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))} />
        </div>
        {err && <div className="alert alert-danger py-2 small">{err}</div>}
        <button className="btn btn-primary btn-lg aa-btn-grad w-100" disabled={pin.length < 4}>Unlock</button>
      </form>
    </div>
  );
}

// ------------------------------------------------------------------ helpers over the log
const STAGE_TO_STEP = { 'Track replies': 'Find jobs' };
const STEP_INFO = {
  'Find jobs': 'Gmail replies, company career pages (career-ops scan), then LinkedIn lists: Easy Apply rejected, Apply links followed',
  Route: 'Duplicate check against Applications and Rejected, then the company portal is chosen',
  Score: 'career-ops rates the JD, 7-year rule, tailored resume, ATS and hiring-manager scores',
  'Log in': 'Portal sign-in: Google, password, new account with Gmail verification, email codes, CAPTCHA pause',
  Fill: 'Every field answered from your Q/A tab (matched by meaning), resume uploaded, new questions to Q/A',
  Check: 'Every field read back and the form checked for errors',
  Submit: 'Dry run stops before Submit; in Submit mode it submits and waits for the confirmation',
};
const clean = (txt) => {
  const s = (txt || '').replace(/^#+ /, '');
  const m = s.match(/^(\d{2}:\d{2}:\d{2})\s+(?:(OK|FAIL)\s+)?(.*)$/s);
  return m ? { ts: m[1], mark: m[2] || '', text: m[3] } : { ts: '', mark: '', text: s };
};
const stepOf = (ev) => (ev.stage ? (STAGE_TO_STEP[ev.stage] || ev.stage) : (ev.kind === 'job' ? 'Route' : ''));
function currentRun(lines) {
  let i = -1;
  lines.forEach((l, k) => { if (l.kind === 'run_start') i = k; });
  return i < 0 ? lines : lines.slice(i);
}
function funnel(run) {
  const f = { found: 0, old: 0, easy: 0, routed: 0, rejected: 0, gate1: 0, gate2: 0, ready: 0, waiting: 0, skipped: 0, failed: 0 };
  for (const l of run) {
    const t = l.text || '';
    let m;
    if ((m = t.match(/found (\d+) jobs/))) f.found += Number(m[1]);
    if ((m = t.match(/; (\d+) posted [\d.]+\+ hours ago/))) f.old += Number(m[1]);
    if (/Easy Apply/.test(t) && /rejected|skipped/i.test(t)) f.easy += 1;
    if (/\): (Apply|Apply now|Apply on company website) ->/.test(t)) f.routed += 1;
    if (/rejected - Requires/.test(t)) f.rejected += 1;
    if (/Gate 1 passed/.test(t)) f.gate1 += 1;
    if (/Gate 2 passed/.test(t)) f.gate2 += 1;
    if (/Result: READY TO SUBMIT/i.test(t)) f.ready += 1;
    if (/Result: WAITING/.test(t)) f.waiting += 1;
    if (/Result: SKIPPED/.test(t)) f.skipped += 1;
    if (/Result: (FAILED|MANUAL)/.test(t)) f.failed += 1;
  }
  return f;
}
function ago(iso, now) {
  if (!iso) return '';
  const s = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  return s < 60 ? `${s}s ago` : `${Math.floor(s / 60)}m ${s % 60}s ago`;
}
function useNow() {
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, []);
  return now;
}

// ------------------------------------------------------------------ pipeline (stepper, now, funnel, step detail)
function PipelineDetail({ lines, status }) {
  const running = status?.running;
  const run = useMemo(() => currentRun(lines), [lines]);
  const by = useMemo(() => {
    const o = Object.fromEntries(STEPS.map((s) => [s, []]));
    for (const l of run) { const s = stepOf(l); if (o[s] && l.kind !== 'run_start') o[s].push(l); }
    return o;
  }, [run]);
  const last = useMemo(() => [...run].reverse().find((l) => l.kind === 'step' || l.kind === 'job'), [run]);
  const [pick, setPick] = useState('');
  const now = useNow();
  const at = STEPS.indexOf(status?.step);
  const shown = pick || status?.step || 'Find jobs';
  const f = funnel(run);
  const lastC = last ? clean(last.text) : null;
  const stats = [
    ['Jobs found', f.found, 'search', 'primary'], ['Older than 48 h', f.old, 'clock-history', 'secondary'],
    ['Easy Apply', f.easy, 'x-circle', 'secondary'], ['To company page', f.routed, 'box-arrow-up-right', 'info'],
    ['Too senior', f.rejected, 'person-x', 'secondary'], ['Passed career-ops', f.gate1, 'check2-circle', 'primary'],
    ['Passed ATS/HM', f.gate2, 'patch-check', 'primary'], ['Ready (dry run)', f.ready, 'rocket-takeoff', 'success'],
    ['Waiting on you', f.waiting, 'hourglass-split', 'warning'], ['Skipped / failed', f.skipped + f.failed, 'exclamation-octagon', 'danger'],
  ];
  return (
    <div className="card aa-card border-0 shadow-sm">
      <div className="card-header bg-transparent border-0 d-flex align-items-center gap-2 pt-3">
        <span className="aa-kicker">Pipeline</span>
        <span className="badge rounded-pill bg-body-tertiary text-body border fw-normal small d-none d-md-inline">click a step for its details</span>
      </div>
      <div className="card-body pt-1">
        <ol className="aa-steps list-unstyled mb-0">
          {STEPS.map((s, i) => {
            const st = !running ? (by[s].length ? 'done' : '') : i < at ? 'done' : i === at ? 'on' : '';
            const bad = by[s].filter((l) => l.ok === false).length;
            return (
              <li key={s} className={`${st} ${shown === s ? 'sel' : ''}`} onClick={() => setPick(pick === s ? '' : s)}>
                <span className="aa-dot">{st === 'done' ? <Bi name="check-lg" /> : <Bi name={STEP_ICON[s]} />}</span>
                <span className="aa-lbl">{s}</span>
                <span className="aa-cnt">{by[s].length || '—'}{bad ? <em className="text-danger"> · {bad}✗</em> : null}</span>
              </li>
            );
          })}
        </ol>

        <div className={`aa-now d-flex align-items-center gap-3 mt-3 p-3 rounded-4 ${running ? 'on' : ''}`}>
          {running ? <span className="spinner-grow spinner-grow-sm text-success" role="status" /> : <Bi name="pause-circle" className="text-body-secondary" />}
          <div className="flex-grow-1 min-w-0">
            <div className="aa-kicker small">{running ? `Now · ${status?.step || 'Starting'}` : 'Last activity'}</div>
            <div className="fw-semibold text-break">{lastC ? lastC.text : 'Nothing yet. Press Start.'}</div>
          </div>
          {last?.time && <span className="small text-body-secondary text-nowrap">{ago(last.time, now)}</span>}
        </div>

        <div className="row row-cols-2 row-cols-md-5 g-2 mt-2">
          {stats.map(([k, v, ic, tone]) => (
            <div className="col" key={k}>
              <div className={`aa-stat h-100 ${v ? `has text-${tone}` : ''}`}>
                <div className="d-flex align-items-center gap-2"><Bi name={ic} /><b>{v}</b></div>
                <div className="small text-body-secondary">{k}</div>
              </div>
            </div>
          ))}
        </div>

        <div className="card mt-3 border aa-sub">
          <div className="card-header bg-body-tertiary">
            <div className="fw-semibold"><Bi name={STEP_ICON[shown]} className="me-2" />{shown}</div>
            <div className="small text-body-secondary">{STEP_INFO[shown]}</div>
          </div>
          <ul className="list-group list-group-flush aa-sd">
            {by[shown]?.length ? by[shown].slice(-80).map((l) => {
              const c = clean(l.text);
              const ok = l.ok === true || c.mark === 'OK';
              const bad = l.ok === false || c.mark === 'FAIL';
              const sub = /^\s*•/.test(c.text);
              const why = /^Why /.test(c.text);
              return (
                <li key={l.seq} className={`list-group-item d-flex gap-2 ${sub ? 'aa-sub-item' : ''} ${why ? 'aa-why' : ''} ${l.kind === 'job' ? 'aa-jobline' : ''}`}>
                  <span className={`aa-ic ${bad ? 'text-danger' : ok ? 'text-success' : 'text-body-secondary'}`}>
                    {sub ? '' : bad ? <Bi name="x-circle-fill" /> : ok ? <Bi name="check-circle-fill" /> : l.kind === 'job' ? <Bi name="briefcase-fill" /> : <Bi name="dot" />}
                  </span>
                  <span className="aa-ts text-body-secondary">{c.ts}</span>
                  <span className={`text-break ${bad ? 'text-danger' : ok ? 'text-success' : ''}`}>{c.text}</span>
                </li>
              );
            }) : <li className="list-group-item text-body-secondary small">Nothing has happened in this step yet in this run.</li>}
          </ul>
        </div>
      </div>
    </div>
  );
}


// ------------------------------------------------------------------ where jobs come from: portal scan + LinkedIn
function dur(a, b) {
  if (!a) return '';
  const s = Math.max(0, Math.round(((b ? new Date(b) : new Date()) - new Date(a)) / 1000));
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`;
}
function sourceState(run) {
  const P = { state: 'waiting', start: null, end: null, newPosts: null, last: '' };
  const L = { state: 'waiting', start: null, end: null, lists: new Set(), found: 0, old: 0, opened: 0, easy: 0,
    followed: 0, setup: '', last: '' };
  for (const l of run) {
    const t = clean(l.text).text;
    if (/career-ops: scanning company portals/.test(t)) {
      if (/failed|timed out|stopped/.test(t)) { P.state = 'failed'; P.end = l.time; } else { P.state = 'running'; P.start = l.time; }
    }
    if (P.state === 'running' && /career-ops: queueing new postings/.test(t)) P.last = 'Adding new postings to the scoring queue';
    let m;
    if ((m = t.match(/^Company career pages: portal scan (finished|ended with an error), (\d+) new/))) {
      P.state = m[1] === 'finished' ? 'done' : 'failed'; P.end = l.time; P.newPosts = Number(m[2]);
    }
    if ((m = t.match(/^LinkedIn: started \((.*)\)$/))) { L.state = 'running'; L.start = l.time; L.setup = m[1]; }
    if (/Settings has no LinkedIn/.test(t)) L.state = 'off';
    if (L.state === 'running') {
      if ((m = t.match(/^List "([^"]+)": found (\d+) jobs/))) { L.lists.add(m[1]); L.found += Number(m[2]); }
      if ((m = t.match(/; (\d+) posted [\d.]+\+ hours ago/))) L.old += Number(m[1]);
      if (/^Job \d+ \(/.test(t)) L.opened += 1;
      if (/^Job \d+ .*Easy Apply/.test(t)) L.easy += 1;
      if ((m = t.match(/^LinkedIn: (\d+) jobs with an external Apply link/))) { L.followed = Number(m[1]); L.state = 'done'; L.end = l.time; }
      if (/^Run stopped: LinkedIn/.test(t) || /^LinkedIn warning|LinkedIn stopped/i.test(t)) { L.state = 'failed'; L.end = l.time; }
      if (l.kind === 'step' && l.stage === 'Find jobs') L.last = t;
    }
  }
  if (L.state === 'running') L.followed = run.filter((l) => /\): (Apply|Apply now|Apply on company website) ->/.test(l.text || '')).length;
  return { P, L };
}
const SRC_BADGE = {
  waiting: ['bg-body-tertiary text-body border', 'Waiting', 'hourglass'], running: ['text-bg-info', 'Running', ''],
  done: ['text-bg-success', 'Done', 'check-circle'], failed: ['text-bg-danger', 'Stopped', 'x-circle'],
  off: ['bg-body-tertiary text-body border', 'Off', 'slash-circle'],
};
function SrcBadge({ state }) {
  const [cls, label, ic] = SRC_BADGE[state] || SRC_BADGE.waiting;
  return (
    <span className={`badge rounded-pill ${cls} d-inline-flex align-items-center gap-1`}>
      {state === 'running' ? <span className="spinner-border spinner-border-sm" style={{ width: '.7rem', height: '.7rem' }} /> : <Bi name={ic} />}{label}
    </span>
  );
}
function Sources({ lines, running }) {
  const run = useMemo(() => currentRun(lines), [lines]);
  const { P, L } = useMemo(() => sourceState(run), [run]);
  useNow();
  const pState = !running && P.state === 'waiting' ? 'waiting' : P.state;
  return (
    <div className="row g-3">
      <div className="col-md-6">
        <div className={`card aa-card aa-src border-0 shadow-sm h-100 ${P.state === 'running' ? 'aa-src-on' : ''}`}>
          <div className="card-body">
            <div className="d-flex align-items-center gap-3">
              <span className="aa-src-ic"><Bi name="buildings" /></span>
              <div className="flex-grow-1 min-w-0">
                <div className="aa-kicker">Step 1 · Company career pages</div>
                <div className="fw-semibold">career-ops portal scan</div>
              </div>
              <SrcBadge state={pState} />
            </div>
            <div className="row g-2 mt-2 text-center">
              <div className="col"><div className="aa-mini"><b>{P.newPosts ?? '—'}</b><span>new postings</span></div></div>
              <div className="col"><div className="aa-mini"><b>{P.start ? dur(P.start, P.end) : '—'}</b><span>{P.state === 'running' ? 'running for' : 'took'}</span></div></div>
            </div>
            <div className="small text-body-secondary mt-2 text-truncate">
              {P.state === 'running' ? (P.last || 'Checking the career pages of the companies in your career-ops list…')
                : P.state === 'done' ? 'Greenhouse, Ashby, Lever, Workable and other boards checked directly; no LinkedIn involved'
                  : P.state === 'failed' ? 'The scan ended with an error; see the live log'
                    : 'Runs first in every run'}
            </div>
          </div>
        </div>
      </div>
      <div className="col-md-6">
        <div className={`card aa-card aa-src border-0 shadow-sm h-100 ${L.state === 'running' ? 'aa-src-on' : ''}`}>
          <div className="card-body">
            <div className="d-flex align-items-center gap-3">
              <span className="aa-src-ic aa-src-li"><Bi name="linkedin" /></span>
              <div className="flex-grow-1 min-w-0">
                <div className="aa-kicker">Step 2 · LinkedIn</div>
                <div className="fw-semibold text-truncate" title={L.setup}>{L.setup || 'Your LinkedIn job lists'}</div>
              </div>
              <SrcBadge state={L.state} />
            </div>
            <div className="row g-2 mt-2 text-center">
              <div className="col"><div className="aa-mini"><b>{L.found || '—'}</b><span>found</span></div></div>
              <div className="col"><div className="aa-mini"><b>{L.old || 0}</b><span>too old</span></div></div>
              <div className="col"><div className="aa-mini"><b>{L.opened || 0}</b><span>opened</span></div></div>
              <div className="col"><div className="aa-mini"><b>{L.easy || 0}</b><span>Easy Apply</span></div></div>
              <div className="col"><div className="aa-mini text-success"><b>{L.followed || 0}</b><span>to company</span></div></div>
            </div>
            <div className="small text-body-secondary mt-2 text-truncate">
              {L.state === 'running' ? (L.last || 'Opening LinkedIn…') : L.state === 'done' ? `Finished in ${dur(L.start, L.end)}`
                : L.state === 'failed' ? 'LinkedIn stopped the scan (warning or sign-in); see the live log'
                  : L.state === 'off' ? 'No LinkedIn lists or searches in Settings' : 'Runs after the portal scan'}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ company career pages: one row per company
const PORTAL_STATUS = {
  waiting: ['secondary', 'In this scan', 'clock'], reachable: ['success', 'Read', 'check-circle'],
  partial: ['warning', 'Partly read', 'exclamation-triangle'], 'not read': ['secondary', 'No answer recorded', 'dash-circle'],
};
function Portals({ portals, running }) {
  const [open, setOpen] = useState(true);
  const [q, setQ] = useState('');
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (portals?.state !== 'running') return undefined;
    const t = setInterval(() => setTick((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, [portals?.state]);
  if (!portals || !portals.companies?.length) return null;
  const { state, companies, total, new: fresh } = portals;
  const busy = state === 'running';
  const ago = portals.started ? Math.max(0, Math.round((Date.now() - new Date(portals.started).getTime()) / 1000) + 0 * tick) : 0;
  const mins = `${Math.floor(ago / 60)}m ${String(ago % 60).padStart(2, '0')}s`;
  const read = companies.filter((c) => c.status === 'reachable' || c.status === 'partial').length;
  const withNew = companies.filter((c) => c.new > 0).length;
  const order = (c) => (c.new > 0 ? 0 : c.status === 'waiting' ? 1 : c.status === 'reachable' || c.status === 'partial' ? 2 : 3);
  const shown = [...companies].filter((c) => !q || c.name.toLowerCase().includes(q.toLowerCase()) || c.board.toLowerCase().includes(q.toLowerCase()))
    .sort((a, b) => order(a) - order(b) || b.new - a.new || a.name.localeCompare(b.name));
  return (
    <div className="card aa-card border-0 shadow-sm">
      <div className="card-header bg-transparent border-0 d-flex align-items-center gap-2 pt-3 flex-wrap">
        <span className="aa-kicker">company career pages</span>
        <span className="badge rounded-pill text-bg-primary">{total} companies</span>
        {busy && running && <span className="badge rounded-pill text-bg-info"><span className="spinner-border spinner-border-sm me-1" style={{ width: '.7rem', height: '.7rem' }} />reading all pages · {mins}</span>}
        {!busy && <span className={`badge rounded-pill text-bg-${state === 'failed' ? 'danger' : 'success'}`}>{state === 'failed' ? 'scan ended with an error' : `${fresh} new posting${fresh === 1 ? '' : 's'} at ${withNew} compan${withNew === 1 ? 'y' : 'ies'}`}</span>}
        {!busy && <span className="badge rounded-pill text-bg-secondary">{read} of {total} read</span>}
        <button type="button" className="btn btn-sm btn-link ms-auto text-decoration-none" onClick={() => setOpen(!open)}>
          {open ? 'Hide' : 'Show'} companies <Bi name={open ? 'chevron-up' : 'chevron-down'} />
        </button>
      </div>
      <div className="card-body pt-1">
        <div className="progress aa-progress" role="progressbar" aria-valuenow={busy ? 0 : 100} aria-valuemin="0" aria-valuemax="100">
          <div className={`progress-bar aa-grad-bar ${busy ? 'progress-bar-striped progress-bar-animated' : ''}`} style={{ width: busy ? '100%' : `${total ? Math.round((read / total) * 100) : 0}%` }}>
            {busy ? 'career-ops reads the pages in parallel; each company shows its result when the scan ends' : `${read} / ${total}`}
          </div>
        </div>
        {open && (
          <>
            <input className="form-control form-control-sm mt-2" placeholder="Find a company or board (Workday, Greenhouse...)" value={q} onChange={(e) => setQ(e.target.value)} />
            <ul className="list-group list-group-flush mt-2 aa-scorelist">
              {shown.map((c) => {
                const [tone, label, ic] = PORTAL_STATUS[c.status] || PORTAL_STATUS['not read'];
                return (
                  <li key={c.name} className="list-group-item d-flex align-items-center gap-3 px-1">
                    <Avatar name={c.name} />
                    <div className="flex-grow-1 min-w-0">
                      <div className="fw-semibold text-truncate">{c.name}</div>
                      <div className="small text-body-secondary text-truncate">{c.board || 'board not set'}</div>
                    </div>
                    {c.new > 0 && <span className="badge rounded-pill text-bg-success fs-6">{c.new} new</span>}
                    <span className={`badge text-bg-${tone} d-inline-flex align-items-center gap-1`}><Bi name={ic} />{label}</span>
                  </li>
                );
              })}
              {!shown.length && <li className="list-group-item text-body-secondary px-1">No company matches "{q}".</li>}
            </ul>
          </>
        )}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ career-ops scoring: job by job
const SCORE_STATUS = {
  queued: ['secondary', 'Queued', 'clock'], scoring: ['info', 'Scoring', ''], scored: ['success', 'Scored', 'check-circle'],
  unreadable: ['warning', "Page couldn't be read", 'exclamation-triangle'], skipped: ['secondary', 'Skipped by career-ops', 'slash-circle'],
};
function Scoring({ scoring, running }) {
  const [open, setOpen] = useState(true);
  if (!scoring || !scoring.jobs?.length) return null;
  const { jobs, done, total } = scoring;
  const pct = total ? Math.round((done / total) * 100) : 0;
  const busy = jobs.filter((j) => j.status === 'scoring').length;
  const order = { scoring: 0, queued: 1, scored: 2, unreadable: 3, skipped: 4 };
  const sorted = [...jobs].sort((a, b) => order[a.status] - order[b.status] || (Number(b.score) || 0) - (Number(a.score) || 0));
  return (
    <div className="card aa-card border-0 shadow-sm">
      <div className="card-header bg-transparent border-0 d-flex align-items-center gap-2 pt-3">
        <span className="aa-kicker">career-ops scoring</span>
        <span className="badge rounded-pill text-bg-primary">{done} / {total} scored</span>
        {busy > 0 && running && <span className="badge rounded-pill text-bg-info"><span className="spinner-border spinner-border-sm me-1" style={{ width: '.7rem', height: '.7rem' }} />{busy} in progress</span>}
        <button type="button" className="btn btn-sm btn-link ms-auto text-decoration-none" onClick={() => setOpen(!open)}>
          {open ? 'Hide' : 'Show'} jobs <Bi name={open ? 'chevron-up' : 'chevron-down'} />
        </button>
      </div>
      <div className="card-body pt-1">
        <div className="progress aa-progress" role="progressbar" aria-valuenow={pct} aria-valuemin="0" aria-valuemax="100">
          <div className={`progress-bar aa-grad-bar ${running && done < total ? 'progress-bar-striped progress-bar-animated' : ''}`} style={{ width: `${pct}%` }}>{pct}%</div>
        </div>
        {open && (
          <ul className="list-group list-group-flush mt-2 aa-scorelist">
            {sorted.map((j) => {
              const [tone, label, ic] = SCORE_STATUS[j.status] || SCORE_STATUS.queued;
              const sc = Number(j.score);
              return (
                <li key={j.id} className="list-group-item d-flex align-items-center gap-3 px-1" title={j.note || j.url}>
                  <Avatar name={j.name} />
                  <div className="flex-grow-1 min-w-0">
                    <div className="fw-semibold text-truncate">{j.name}</div>
                    <div className="small text-body-secondary text-truncate">{j.note || (j.url || '').replace(/^https?:\/\/(www\.)?/, '').split('?')[0]}</div>
                  </div>
                  {j.score ? (
                    <span className={`badge rounded-pill fs-6 ${sc >= MIN.career_ops ? 'text-bg-success' : 'text-bg-danger'}`}>{j.score}/5</span>
                  ) : null}
                  <span className={`badge text-bg-${tone} d-inline-flex align-items-center gap-1`}>
                    {j.status === 'scoring' ? <span className="spinner-border spinner-border-sm" style={{ width: '.7rem', height: '.7rem' }} /> : <Bi name={ic} />}
                    {label}
                  </span>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ current job + today
function Ring({ label, value, min }) {
  if (value == null || value === '') return null;
  const v = Number(value);
  return (
    <div className={`aa-ring ${v >= min ? 'ok' : 'low'}`} style={{ '--p': Math.max(0, Math.min(1, v / 5)) }} title={`${label} ${value}/5 (min ${min})`}>
      <div className="aa-ring-in"><b>{value}</b><span>{label}</span></div>
    </div>
  );
}
function CurrentJob({ job, running }) {
  return (
    <div className="card aa-card border-0 shadow-sm h-100">
      <div className="card-header bg-transparent border-0 pt-3 d-flex align-items-center gap-2">
        {running ? <span className="spinner-grow spinner-grow-sm text-success" /> : null}<span className="aa-kicker">Current job</span>
      </div>
      <div className="card-body pt-1">
        {running && job && job.company ? (
          <>
            <div className="d-flex align-items-center gap-3">
              <Avatar name={job.company} size="lg" />
              <div className="min-w-0"><div className="fs-5 fw-bold text-truncate">{job.company}</div>
                <div className="text-body-secondary text-truncate">{job.role}</div></div>
            </div>
            <div className="d-flex flex-wrap gap-2 mt-3">
              {job.site && <span className="badge rounded-pill bg-body-tertiary text-body border"><Bi name="globe2" className="me-1" />{job.site}</span>}
              {job.page && <span className="badge rounded-pill bg-body-tertiary text-body border"><Bi name="file-earmark-text" className="me-1" />form page {job.page}</span>}
            </div>
            <div className="d-flex gap-3 mt-3 flex-wrap">
              <Ring label="career-ops" value={job.career_ops} min={MIN.career_ops} />
              <Ring label="ATS" value={job.ats} min={MIN.ats} />
              <Ring label="HM" value={job.hm} min={MIN.hm} />
            </div>
          </>
        ) : (
          <div className="text-center text-body-secondary py-4">
            <Bi name={running ? 'radar' : 'moon-stars'} className="fs-1 d-block mb-2 opacity-50" />
            {running ? 'Looking for jobs…' : 'Not running. Press Start to begin.'}
          </div>
        )}
      </div>
    </div>
  );
}
function Today({ today }) {
  const s = today?.by_status || {};
  const n = (k) => s[k] || 0;
  const tiles = [
    ['Applied', n('APPLIED'), 'send-check', 'success'], ['Ready (dry run)', n('READY TO SUBMIT (DRY RUN)') + n('READY TO SUBMIT (dry run)'), 'rocket-takeoff', 'primary'],
    ['Waiting', n('WAITING ON YOUR ANSWERS'), 'hourglass-split', 'warning'], ['Manual', n('MANUAL APPLY'), 'hand-index', 'warning'],
    ['Skipped', n('SKIPPED') + n('ALREADY APPLIED'), 'skip-forward', 'secondary'], ['Failed', n('FAILED'), 'exclamation-octagon', 'danger'],
  ];
  const sub = today?.submitted_today ?? 0;
  const max = today?.max_submissions ?? 100;
  return (
    <div className="card aa-card border-0 shadow-sm h-100">
      <div className="card-header bg-transparent border-0 pt-3 d-flex align-items-center gap-2">
        <span className="aa-kicker">Today</span>
        {today?.mode && <span className={`badge rounded-pill ${today.mode === 'SUBMIT' ? 'text-bg-danger' : 'bg-body-tertiary text-body border'}`}>{today.mode}</span>}
      </div>
      <div className="card-body pt-1">
        <div className="row row-cols-3 g-2">
          {tiles.map(([k, v, ic, tone]) => (
            <div className="col" key={k}>
              <div className={`aa-tile bg-${tone}-subtle text-${tone}-emphasis`}>
                <Bi name={ic} /><div className="fs-3 fw-bold lh-1 mt-1">{v}</div><div className="small opacity-75">{k}</div>
              </div>
            </div>
          ))}
        </div>
        <div className="d-flex justify-content-between small text-body-secondary mt-3 mb-1"><span>Submissions today</span><b className="text-body">{sub} / {max}</b></div>
        <div className="progress aa-progress-thin"><div className="progress-bar aa-grad-bar" style={{ width: `${Math.min(100, (sub / max) * 100)}%` }} /></div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ live log (terminal)
function LiveLog({ lines }) {
  const box = useRef(null);
  const [follow, setFollow] = useState(true);
  useEffect(() => { if (follow && box.current) box.current.scrollTop = box.current.scrollHeight; }, [lines, follow]);
  return (
    <div className="card aa-card border-0 shadow-sm">
      <div className="card-header bg-transparent border-0 pt-3 d-flex align-items-center gap-2">
        <span className="aa-kicker">Live log</span>
        <div className="form-check form-switch ms-auto mb-0">
          <input className="form-check-input" type="checkbox" role="switch" id="follow" checked={follow} onChange={(e) => setFollow(e.target.checked)} />
          <label className="form-check-label small" htmlFor="follow">Follow</label>
        </div>
      </div>
      <div className="card-body pt-1">
        <div className="aa-term" ref={box}>
          <div className="aa-term-bar"><span /><span /><span /></div>
          {lines.length === 0 && <div className="opacity-50">Nothing yet. Press Start.</div>}
          {lines.map((l) => {
            const c = clean(l.text);
            const ok = l.ok === true || c.mark === 'OK';
            const bad = l.ok === false || c.mark === 'FAIL';
            return (
              <div key={l.seq} className={`aa-line k-${l.kind} ${bad ? 'bad' : ''} ${ok ? 'good' : ''}`}>
                {c.ts && <span className="ts">{c.ts}</span>}<span className="tx">{c.text}</span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

const pillTone = (status) => {
  const s = (status || '').toUpperCase();
  if (s.startsWith('APPLIED')) return 'success';
  if (s.startsWith('READY')) return 'primary';
  if (s.startsWith('WAITING') || s.startsWith('MANUAL')) return 'warning';
  if (s.startsWith('FAILED')) return 'danger';
  return 'secondary';
};
const outTone = (o) => ({ Offer: 'success', Selected: 'success', Interview: 'success', Assessment: 'warning', Rejected: 'danger', Awaiting: 'primary' }[o] || 'secondary');

function Recent({ rows, onRetry }) {
  const [open, setOpen] = useState('');
  return (
    <div className="card aa-card border-0 shadow-sm">
      <div className="card-header bg-transparent border-0 pt-3 d-flex align-items-center gap-2">
        <span className="aa-kicker">Recent results and outcomes</span>
        <span className="badge rounded-pill bg-body-tertiary text-body border fw-normal small d-none d-md-inline">click a row for the reason</span>
      </div>
      <div className="table-responsive">
        <table className="table table-hover align-middle mb-0 aa-table">
          <thead><tr><th>Job</th><th>Site</th><th>Result</th><th>Outcome</th><th /></tr></thead>
          <tbody>
            {(rows || []).length === 0 && <tr><td colSpan={5} className="text-body-secondary">No jobs today yet.</td></tr>}
            {(rows || []).map((r) => {
              const k = r.job_id + r.status;
              return (
                <React.Fragment key={k}>
                  <tr className="aa-click" onClick={() => setOpen(open === k ? '' : k)}>
                    <td><div className="d-flex align-items-center gap-2"><Avatar name={r.company} />
                      <div className="min-w-0"><div className="fw-semibold text-truncate">{r.company}</div><div className="small text-body-secondary text-truncate">{r.role}</div></div></div></td>
                    <td><span className="badge rounded-pill bg-body-tertiary text-body border fw-normal">{r.site}</span></td>
                    <td><span className={`badge rounded-pill text-bg-${pillTone(r.status)}`}>{r.status}</span></td>
                    <td>{r.outcome ? <span className={`badge rounded-pill text-bg-${outTone(r.outcome)}`}>{r.outcome}</span> : <span className="text-body-secondary small">None</span>}</td>
                    <td className="text-end">{RETRYABLE.has(r.status) && (
                      <button type="button" className="btn btn-sm btn-outline-secondary" onClick={(e) => { e.stopPropagation(); onRetry(r.job_id); }}><Bi name="arrow-repeat" /> Retry</button>)}</td>
                  </tr>
                  {open === k && (
                    <tr><td colSpan={5} className="bg-body-tertiary">
                      <ul className="mb-0 small aa-why-list">
                        {(r.detail || 'No details recorded.').split(/\s;\s|\.\s(?=Why:|Red flags:)/).map((x, i) => <li key={i}>{x}</li>)}
                      </ul>
                    </td></tr>
                  )}
                </React.Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function History() {
  const [data, setData] = useState(null);
  const [filter, setFilter] = useState('All');
  const [q, setQ] = useState('');
  useEffect(() => { api('/api/history').then(setData).catch(() => setData({ runs: [], applications: [] })); }, []);
  const apps = useMemo(() => (data?.applications || []).filter((a) =>
    (filter === 'All' || a.outcome === filter) && (!q || `${a.company} ${a.role}`.toLowerCase().includes(q.toLowerCase()))), [data, filter, q]);
  if (!data) return <div className="text-center py-5"><span className="spinner-border text-primary" /></div>;
  return (
    <div className="d-grid gap-3">
      <div className="card aa-card border-0 shadow-sm">
        <div className="card-header bg-transparent border-0 pt-3 d-flex flex-wrap align-items-center gap-2">
          <span className="aa-kicker">Applications</span><span className="badge rounded-pill text-bg-primary">{apps.length}</span>
          <div className="input-group input-group-sm ms-md-auto" style={{ maxWidth: 280 }}>
            <span className="input-group-text"><Bi name="search" /></span>
            <input className="form-control" placeholder="Search company or role" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
        </div>
        <div className="px-3 pb-2 d-flex flex-wrap gap-1">
          {OUTCOMES.map((o) => (
            <button type="button" key={o} className={`btn btn-sm rounded-pill ${filter === o ? 'btn-primary aa-btn-grad' : 'btn-outline-secondary'}`} onClick={() => setFilter(o)}>{o}</button>
          ))}
        </div>
        <div className="table-responsive">
          <table className="table table-hover align-middle mb-0 aa-table">
            <thead><tr><th>Applied</th><th>Job</th><th>How</th><th>Scores</th><th>Outcome</th></tr></thead>
            <tbody>
              {apps.length === 0 && <tr><td colSpan={5} className="text-body-secondary">No applications yet.</td></tr>}
              {apps.map((a) => (
                <tr key={a.job_id + a.date}>
                  <td className="text-nowrap">{a.date}</td>
                  <td><div className="d-flex align-items-center gap-2"><Avatar name={a.company} /><div>
                    <a href={a.url} target="_blank" rel="noreferrer" className="fw-semibold text-decoration-none">{a.company} <Bi name="box-arrow-up-right" className="small" /></a>
                    <div className="small text-body-secondary">{a.role}</div></div></div></td>
                  <td>{a.applied}{a.confirmation === 'Yes' ? <Bi name="patch-check-fill" className="text-success ms-1" /> : null}</td>
                  <td className="small">{[a.career_ops, a.ats, a.hm].filter(Boolean).join(' / ')}</td>
                  <td><span className={`badge rounded-pill text-bg-${outTone(a.outcome)}`}>{a.outcome}</span>
                    {a.outcome_date && <div className="small text-body-secondary">{a.outcome_date}</div>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      <div className="card aa-card border-0 shadow-sm">
        <div className="card-header bg-transparent border-0 pt-3"><span className="aa-kicker">Past runs</span></div>
        <div className="table-responsive">
          <table className="table table-sm table-hover align-middle mb-0 aa-table">
            <thead><tr><th>Started</th><th>Mode</th><th>Summary</th></tr></thead>
            <tbody>
              {data.runs.map((r) => (
                <tr key={r.id}><td className="text-nowrap">{r.started}</td>
                  <td><span className={`badge rounded-pill ${r.mode === 'SUBMIT' ? 'text-bg-danger' : 'bg-body-tertiary text-body border'}`}>{r.mode}</span></td>
                  <td className="small">{r.summary || 'unfinished'}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ app
export default function App() {
  const [theme, setTheme] = useTheme();
  const [authed, setAuthed] = useState(null);
  const [tab, setTab] = useState('live');
  const [status, setStatus] = useState(null);
  const [today, setToday] = useState(null);
  const [lines, setLines] = useState([]);
  const [scoring, setScoring] = useState(null);
  const [portals, setPortals] = useState(null);
  const [dry, setDry] = useState(true);
  const [review, setReview] = useState(false);          // Review: fill, hold the form open, you click Submit
  const [msg, setMsg] = useState('');
  const pending = useRef(null);

  const refresh = useCallback(async () => {
    try { const st = await api('/api/status'); setStatus(st); if (st.scoring !== undefined) setScoring(st.scoring); if (st.portals !== undefined) setPortals(st.portals); setAuthed(true); }
    catch (e) { if (e.login) setAuthed(false); }
  }, []);
  const refreshToday = useCallback(() => api('/api/today').then(setToday).catch(() => {}), []);

  useEffect(() => { refresh(); }, [refresh]);

  useEffect(() => {
    if (!authed) return undefined;
    refreshToday();
    api('/api/log').then(setLines).catch(() => {});
    const es = new EventSource('/api/events');
    es.onmessage = (m) => {
      const ev = JSON.parse(m.data);
      if (ev.kind === 'scoring') { setScoring({ jobs: ev.jobs, done: ev.done, total: ev.total, time: ev.time }); return; }
      if (ev.kind === 'portals') { setPortals({ state: ev.state, started: ev.started, total: ev.total, companies: ev.companies, new: ev.new }); return; }
      if (ev.kind === 'run_start') { setScoring(null); setPortals(null); }
      setLines((old) => (old.some((x) => x.seq === ev.seq) ? old : [...old.slice(-400), ev]));
      clearTimeout(pending.current);
      pending.current = setTimeout(() => {
        refresh();
        if (ev.kind === 'idle' || /Result:/.test(ev.text || '')) refreshToday();
      }, 300);
    };
    const t = setInterval(refreshToday, 30000);
    return () => { es.close(); clearInterval(t); };
  }, [authed, refresh, refreshToday]);

  const act = async (path, body, okMsg) => {
    setMsg('');
    try { await api(path, body ?? {}); if (okMsg) setMsg(okMsg); refresh(); refreshToday(); } catch (e) { setMsg(e.message); }
  };

  if (authed === null) return <div className="min-vh-100 d-flex align-items-center justify-content-center"><span className="spinner-border text-primary" /></div>;
  if (!authed) return <Pin onDone={() => { setAuthed(true); refresh(); }} />;

  const running = status?.running;
  const alert = status?.alert;
  const start = () => (dry || window.confirm('Start in SUBMIT mode? Applications will really be submitted.')) && act('/api/start', { dry_run: dry, review }, 'Run started');
  return (
    <>
      <nav className="navbar sticky-top aa-nav border-bottom">
        <div className="container-xl py-1 gap-2">
          <div className="d-flex align-items-center gap-3">
            <div className="aa-logo">AA</div>
            <div className="lh-sm"><div className="fw-bold fs-5">AutoApply</div><div className="small text-body-secondary d-none d-sm-block">Job pipeline control panel</div></div>
            <span className={`badge rounded-pill d-inline-flex align-items-center gap-2 px-3 py-2 ${running ? 'text-bg-success' : 'bg-body-tertiary text-body border'}`}>
              {running ? <span className="spinner-grow spinner-grow-sm" style={{ width: '.6rem', height: '.6rem' }} /> : <Bi name="circle" />}
              {running ? `Running · ${status.mode === 'SETTINGS' ? '…' : status.mode}` : 'Idle'}
            </span>
          </div>
          <div className="d-flex flex-wrap align-items-center gap-2 ms-auto">
            <ThemeSwitch theme={theme} setTheme={setTheme} />
            <div className="btn-group btn-group-sm" role="group" aria-label="Mode">
              <button type="button" disabled={running} className={`btn ${dry && !review ? 'btn-primary aa-btn-grad' : 'btn-outline-secondary'}`} onClick={() => { setDry(true); setReview(false); }}><Bi name="eye" /> Dry run</button>
              <button type="button" disabled={running} className={`btn ${review ? 'btn-success' : 'btn-outline-secondary'}`} onClick={() => { setDry(true); setReview(true); }}><Bi name="hand-index-thumb" /> Review</button>
              <button type="button" disabled={running} className={`btn ${!dry ? 'btn-danger' : 'btn-outline-secondary'}`} onClick={() => { setDry(false); setReview(false); }}><Bi name="send" /> Submit</button>
            </div>
            <button type="button" className="btn btn-primary aa-btn-grad shadow-sm" disabled={running} onClick={start}><Bi name="play-fill" /> Start</button>
            <button type="button" className="btn btn-outline-danger" disabled={!running} onClick={() => act('/api/stop', {}, 'Stopping after the current step')}><Bi name="stop-fill" /> Stop</button>
            <button type="button" className={`btn ${['captcha', 'review'].includes(alert?.kind) ? 'btn-warning aa-pulse' : 'btn-outline-secondary'}`} disabled={!['captcha', 'review'].includes(alert?.kind)}
                    onClick={() => act('/api/continue', {}, 'Continuing')}><Bi name="skip-end-fill" /> Continue</button>
            <button type="button" className="btn btn-outline-secondary" onClick={() => act('/api/retry', { all_failed: true }, "Today's failed jobs will be retried next run")}><Bi name="arrow-repeat" /> Retry failed</button>
          </div>
        </div>
      </nav>

      <main className="container-xl py-4 d-grid gap-3">
        {msg && <div className="alert alert-info alert-dismissible fade show py-2 mb-0" role="status"><Bi name="info-circle" className="me-2" />{msg}
          <button type="button" className="btn-close" onClick={() => setMsg('')} aria-label="Close" /></div>}
        {alert && <div className={`alert ${['captcha', 'review'].includes(alert.kind) ? 'alert-warning' : 'alert-danger'} d-flex align-items-center gap-2 mb-0`} role="alert"><Bi name="exclamation-triangle-fill" />{alert.message}</div>}
        {status?.stopped && !running && <div className="alert alert-danger d-flex align-items-center gap-2 mb-0" role="alert"><Bi name="octagon-fill" />Last run stopped: {status.stopped}</div>}

        <ul className="nav nav-pills aa-tabs">
          <li className="nav-item"><button type="button" className={`nav-link ${tab === 'live' ? 'active' : ''}`} onClick={() => setTab('live')}><Bi name="activity" /> Live</button></li>
          <li className="nav-item"><button type="button" className={`nav-link ${tab === 'history' ? 'active' : ''}`} onClick={() => setTab('history')}><Bi name="clock-history" /> History</button></li>
        </ul>

        {tab === 'live' ? (
          <>
            <Sources lines={lines} running={running} />
            <div className="row g-3">
              <div className="col-lg-8 d-grid gap-3 align-content-start">
                <PipelineDetail lines={lines} status={status} />
                <Portals portals={portals} running={running} />
                <Scoring scoring={scoring} running={running} />
              </div>
              <div className="col-lg-4 d-grid gap-3 align-content-start">
                <CurrentJob job={status?.job} running={running} />
                <Today today={today} />
              </div>
            </div>
            <LiveLog lines={lines} />
            <Recent rows={today?.recent} onRetry={(id) => act('/api/retry', { job_id: id }, `${id} will be retried next run`)} />
          </>
        ) : <History />}
      </main>
    </>
  );
}
