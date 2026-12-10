/* NBR KPI dashboard: READ-ONLY read of the GHL email numbers, run inside a logged-in GHL tab.
 *
 * Runs only on app.gohighlevel.com, location JResmiMkYCKiyhmQ3Aa3, with "Natural Beaded Rows (NBR)" on screen.
 * READ-ONLY GUARD: every request goes through get() or post(). get() is a plain GET. post() refuses anything
 * except the two read-only searches GHL's own report screens use (bounce report, contact count). Nothing in GHL
 * is created, edited, saved, published, paused, scheduled or sent. A request that names any other location is refused.
 * PRIVACY: only totals leave this script. Names, emails, phone numbers and contact IDs are never returned.
 *
 * Output: one text block = JSON + a last line "#check <12 hex>" (sha256 of the JSON). If window.__NBRKPI_SINK is set
 * (http://127.0.0.1:<port>/nbr-kpi/<secret>, made by scripts/mac_daily.sh) the block is posted to that receiver on
 * this Mac only, which saves it to data/raw/. scripts/ui_update.py refuses it if the check doesn't match.
 * The file is one expression that returns a Promise: run it with  await (0, eval)(code)  or paste it after "await ".
 */
(async () => {
  const LOC = 'JResmiMkYCKiyhmQ3Aa3';
  const FORBIDDEN_SHA = ['57dab83bde7432cfc371dc7bbe32eeb6ad582de6638e64b74af116f493a44792']; // WUW location, as a hash
  const WARMUP = { id: 'fbb27d56-05d7-4ab7-9790-b40df87f50c4', name: 'WU 5 – Warm-up Sequence' };
  const DOMAIN = 'mail.nbrtribe.com';
  const TZ = 'America/New_York';
  const B = 'https://backend.leadconnectorhq.com/';
  const S = 'https://services.leadconnectorhq.com/';
  const POST_OK = [B + 'email-isv/feature/bounce-classification/get-data-v2', S + 'contacts/search/count'];

  const fail = (m) => 'NBR-KPI-READ-STOPPED: ' + m;
  if (location.hostname !== 'app.gohighlevel.com') return fail('not app.gohighlevel.com');
  if (!location.pathname.includes('/location/' + LOC + '/')) return fail('the URL is not the NBR location');
  if (!document.body.innerText.includes('Natural Beaded Rows (NBR)')) return fail('"Natural Beaded Rows (NBR)" is not on screen');
  const http = window.SHELL_STORE && window.SHELL_STORE.$http;
  if (!http) return fail('not logged in to GHL (no session)');

  const sha = async (s) => [...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(s)))].map(b => b.toString(16).padStart(2, '0')).join('');
  async function guard(url, payload) {
    const text = url + ' ' + JSON.stringify(payload || {});
    for (const w of text.match(/[A-Za-z0-9]{20}/g) || []) if (FORBIDDEN_SHA.includes(await sha(w))) throw new Error('refused: names the WUW location');
    const locs = text.match(/locationId[=":\s]+([A-Za-z0-9]{20})/g) || [];
    if (locs.some(x => !x.endsWith(LOC))) throw new Error('refused: another location');
  }
  async function get(url, params) { await guard(url, params); return (await http.get(url, { params })).data; }
  async function post(url, body) {
    if (!POST_OK.some(p => url.startsWith(p))) throw new Error('refused: not a read-only search');
    await guard(url, body); return (await http.post(url, body)).data;
  }
  const safe = async (f, dflt = null) => { try { return await f(); } catch (e) { errors.push(String(e && e.message || e).slice(0, 80)); return dflt; } };
  const errors = [];
  // text cleaner: no emails, no long numbers, no URL-ish characters
  const clean = (s) => String(s || '').replace(/<[^>]+>/g, ' ').replace(/[\w.+-]+@[\w-]+\.[\w.]+/g, '(email)')
    .replace(/https?:\S+/g, '').replace(/\[[\d. ]+\]/g, '').replace(/[A-Za-z0-9]{20,}/g, '#').replace(/\d{5,}/g, '#').replace(/[=&;{}"\\]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 140);

  // ---- ET calendar days
  const fmt = new Intl.DateTimeFormat('en-CA', { timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', hourCycle: 'h23' });
  const etParts = (t) => Object.fromEntries(fmt.formatToParts(t).map(p => [p.type, p.value]));
  const etDate = (t) => { const p = etParts(t); return `${p.year}-${p.month}-${p.day}`; };
  function etMidnight(d) { const [y, m, dd] = d.split('-').map(Number); for (const off of [5, 4]) { const t = new Date(Date.UTC(y, m - 1, dd, off)); if (etParts(t).hour === '00') return t; } return new Date(Date.UTC(y, m - 1, dd, 5)); }
  const addDays = (d, n) => { const t = new Date(d + 'T12:00:00Z'); t.setUTCDate(t.getUTCDate() + n); return t.toISOString().slice(0, 10); };
  const now = new Date();
  const today = etDate(now);
  const range = (d) => ({ startDate: etMidnight(d).toISOString(), endDate: new Date(etMidnight(addDays(d, 1)) - 1).toISOString() });
  const days14 = Array.from({ length: 15 }, (_, i) => addDays(today, i - 14));      // 14 full days + today so far
  // BACKFILL mode (one-off, by hand): window.__NBRKPI_BACKFILL = {from:'2026-01-01', to:'2026-03-31'} reads those full days only
  // (same read-only requests, totals only) and skips the "now" parts (notice, list, automations).
  const BF = window.__NBRKPI_BACKFILL && /^\d{4}-\d{2}-\d{2}$/.test(window.__NBRKPI_BACKFILL.from || '') ? window.__NBRKPI_BACKFILL : null;
  const bfDays = [];
  if (BF) { for (let d = BF.from; d <= (BF.to || today) && d < today; d = addDays(d, 1)) bfDays.push(d); }
  const dayList = BF ? bfDays : days14;
  const days8 = BF ? bfDays : days14.slice(-8);
  const pool = async (items, k, f) => { const q = [...items]; await Promise.all(Array.from({ length: k }, async () => { while (q.length) await f(q.shift()); })); };

  // ---- 1. email per ET day (all mail) and the warm-up workflow per day
  const agg = (d, extra) => get(B + 'conversations-reporting/emails/aggregate', { locationId: LOC, provider: 'leadconnector', ...range(d), ...(extra || {}) });
  const pick = (r) => { const x = (r && r.results) || {}; const v = k => (x[k] && x[k].value) || 0;
    return { total: (r && r.total) || 0, accepted: v('accepted'), delivered: v('delivered'), opened: v('opened'), clicked: v('clicked'), complained: v('complained'),
      unsubscribed: v('unsubscribed'), hard: v('permanentFail'), soft: v('temporaryFail'), blocks: v('espIspBlock'), failed: v('failed'), rejected: v('rejected') }; };
  const days = {}, warm = {};
  await pool(dayList, 6, async d => { const r = await safe(() => agg(d)); if (r) days[d] = pick(r); });
  await pool(days8, 6, async d => { const r = await safe(() => agg(d, { source: 'workflow', sourceId: WARMUP.id })); if (r) warm[d] = pick(r); });

  // ---- 2. campaigns: names, schedule, and per-send results
  let camps = [];
  for (let off = 0; off < 600; off += 100) {
    const r = await safe(() => get(B + 'emails/schedule', { locationId: LOC, limit: 100, offset: off }), {});
    const rows = (r && (r.schedules || r.data)) || []; camps.push(...rows); if (rows.length < 100) break;
  }
  const campName = {}; for (const c of camps) { campName[c.id || c._id] = c.name; if (c.bulkRequestId) campName[c.bulkRequestId] = c.name; }
  const since8 = etMidnight(BF ? bfDays[0] || today : addDays(today, -8)).getTime(), until8 = etMidnight(BF ? addDays(bfDays[bfDays.length - 1] || today, 1) : addDays(today, 8)).getTime();
  const tms = (x) => typeof x === 'number' ? x : (x ? Date.parse(x) : NaN);
  // sender as a domain only (never the full address): '' = blank
  const fromDomain = (f) => { const t = String(f || '').trim(); if (!t) return ''; const m = t.match(/@([A-Za-z0-9.-]+)/); return m ? m[1].toLowerCase() : '(no address)'; };
  const sends = [];
  for (const c of camps) {
    if (c.deleted || c.archived || c.emailStatus === 'draft' || c.campaignType === undefined && !c.bulkRequestId && c.emailStatus !== 'scheduled') continue;
    const when = tms(c.dateScheduled) || tms(c.nextProcessingOn) || tms(c.updatedAt);
    const near = [c.dateScheduled, c.nextProcessingOn, c.updatedAt, c.lastUpdatedAt].map(tms).some(t => t >= since8 - 864e6 && t < until8);
    if (!near) continue;   // only campaigns touched in the last ~18 days or due in the next 8
    let b = null;
    if (c.bulkRequestId) b = await safe(() => get(B + 'bulk-actions/request/' + c.bulkRequestId + '/').then(r => r.bulkRequest));
    const start = b && b.sprintSchedule && tms(b.sprintSchedule.startAt);
    const at = start || when;
    if (!(at >= since8 && at < until8)) continue;
    const st = (b && b.stats) || {}, su = st.success || {}, er = st.error || {}, rt = st.rates || {};
    sends.push({ name: clean(c.name), status: c.emailStatus || c.status, at: new Date(at).toISOString(),
      done: b && b.processingCompletedOn || null, scheduled: (c.emailStatus === 'scheduled') || (!b && at > now.getTime()),
      meant: (b && (b.totalCount || b.total)) || c.totalCount || null, processed: st.processed ?? c.processed ?? null, queued: c.queuedCount ?? null,
      accepted: su.accepted ?? null, delivered: su.delivered ?? null, opened: su.opened ?? null, clicked: su.clicked ?? null,
      unsubscribed: su.unsubscribed ?? null, complained: su.complained ?? null, skipped: su.skipped ?? null, rejected: su.rejected ?? null,
      soft: su.temporaryFail ?? null, hard: er.permanentFail ?? null, failed: er.failed ?? null, block_rate: rt.espIspBlock ?? null, paused_count: c.emailStatus === 'paused',
      updated_at: c.updatedAt || c.lastUpdatedAt || null, selected_domain: c.selectedDomain ? clean(c.selectedDomain) : '',
      from_domain: fromDomain(b && b.opSpecs && b.opSpecs.from) });
  }
  sends.sort((a, b) => a.at < b.at ? 1 : -1);

  // ---- 3. why emails failed: tally GHL's error text on failed emails, per day and per send (sample of up to 500 a day)
  const wfs = await safe(() => get(B + 'workflows/', { locationId: LOC }).then(r => r.workflows || []), []);
  const wfName = Object.fromEntries(wfs.map(w => [w.id, w.name]));
  const reasons = {};
  await pool(days8, 4, async d => {
    const t = { total: 0, sampled: 0, reasons: {}, by_source: {} };
    for (let skip = 0; skip < (BF ? 200 : 500); skip += 100) {
      const r = await safe(() => get(B + 'conversations-reporting/emails', { locationId: LOC, status: 'failed', limit: 100, skip, provider: 'leadconnector', ...range(d) }), null);
      const rows = (r && r.results) || []; t.total = (r && r.total) || t.total;
      for (const x of rows) {
        const e = x.error || {}; const why = clean(e.message || e.msg || e.type || 'no reason given') || 'no reason given';
        const id = String(x.campaignId || '').replace(/^workflow_/, '');
        const src = x.source === 'workflow' ? (wfName[id] || 'Other workflow') : (campName[id] || campName[x.campaignStatusId] || (x.source ? clean(x.source) : 'Other'));
        t.sampled++; t.reasons[why] = (t.reasons[why] || 0) + 1;
        const k = clean(src); t.by_source[k] = t.by_source[k] || {}; t.by_source[k][why] = (t.by_source[k][why] || 0) + 1;
      }
      if (rows.length < 100) break;
    }
    reasons[d] = t;
  });

  // ---- 4. bounce report (provider blocks and bounce reasons), yesterday and last 7 days
  const yday = addDays(today, -1);
  const bounce = async (from, to) => {
    const r = await safe(() => post(B + 'email-isv/feature/bounce-classification/get-data-v2?pageSize=10&pageNumber=1&firstClick=false',
      { locationId: LOC, startDate: etMidnight(from).toISOString(), endDate: new Date(etMidnight(addDays(to, 1)) - 1).toISOString() }));
    if (!r) return null;                                            // not read (GHL keeps 3 months) — never shown as 0
    return (r.results || []).map(x => ({ provider: clean(x.recipientProvider), category: clean(x.category), code: clean(x.code), enhanced: clean(x.enhancedCode), kind: clean(x.reason), count: x.count || 0 }));
  };
  const bounces = BF ? null : { yesterday: (await bounce(yday, yday)) || [], last7: (await bounce(addDays(today, -7), yday)) || [] };
  // per day too (kept for good, so the page's date filter can add up any range)
  const bounces_by_day = {};
  await pool(days8.filter(d => d < today), 4, async d => { const r = await bounce(d, d); bounces_by_day[d] = r; });

  let sending = null, list = null, automations = null, warmup = null;
  const loc = await safe(() => get(B + 'locations/' + LOC).then(r => r.location || r), {});
  const C = loc && loc.companyId;
  if (!BF) {
  // ---- 5. GHL sending notice (the same request GHL's own banner makes; it needs the page's user and company)
  const seen = performance.getEntriesByType('resource').map(e => e.name).find(n => n.includes('email-isv/email-blocked-status') && n.includes(LOC));
  const notice = await safe(() => seen ? get(seen) : get(B + 'reporting/notification/revex/email-isv/email-blocked-status', { locationId: LOC, companyId: C }));
  sending = notice ? { show: !!notice.show, title: clean(notice.title || '') } : null;

  }
  // ---- 6. Gmail (Google Postmaster, through GHL's connection)
  let postmaster = null;
  if (C) {
    const q = { locationId: LOC, companyId: C, entityType: 'LOCATION' };
    const list = await safe(() => get(B + 'email-isv/feature/google/postmaster/domain/list', q));
    const dom = ((list && list.domains) || []).find(d => d.domain === DOMAIN);
    const span = { domain: DOMAIN, startDate: BF ? bfDays[0] : addDays(today, -15), endDate: BF ? bfDays[bfDays.length - 1] : yday, ...q };
    const tr = await safe(() => get(B + 'email-isv/feature/google/postmaster/domain/traffic', span));
    const co = await safe(() => get(B + 'email-isv/feature/google/postmaster/domain/compliance', span));
    const cd = co && co.compliance && co.compliance.complianceData, sd = co && co.compliance && co.compliance.subdomainComplianceData;
    const rows = (x) => ((x && x.rowData) || []).map(r => ({ req: clean(r.requirement), status: clean(r.status && r.status.status) }));
    postmaster = { connected: !!(list && list.connected), domain: DOMAIN, compliance: dom ? clean(dom.complianceState) : null,
      refreshed_at: dom && dom.lastRefreshedAt || null,
      days: ((tr && tr.trafficStats) || []).map(t => ({ date: t.date, spam: t.userReportedSpamRatio ?? null, spf: t.spfSuccessRatio ?? null, dkim: t.dkimSuccessRatio ?? null,
        dmarc: t.dmarcSuccessRatio ?? null, error_rate: t.bounceRate ?? null })),
      requirements_domain: rows(cd), requirements_subdomain: rows(sd),
      verdict: cd && cd.deliverabilityStatusVerdict ? { state: clean(cd.deliverabilityStatusVerdict.state && cd.deliverabilityStatusVerdict.state.status), reason: clean(cd.deliverabilityStatusVerdict.reason) } : null,
      one_click_unsub: cd && cd.oneClickUnsubscribeVerdict ? clean(cd.oneClickUnsubscribeVerdict.status && cd.oneClickUnsubscribeVerdict.status.status) : null };
  }

  if (!BF) {
  // ---- 7. the whole list, today: who we can and can't email (counts only)
  const count = (f) => safe(() => post(S + 'contacts/search/count', { locationId: LOC, filters: f.length ? [{ group: 'AND', filters: f }] : [] }).then(r => r.count));
  const E = { field: 'email', operator: 'exists' }, NOE = { field: 'email', operator: 'not_exists' };
  const DE = { field: 'dnd_settings.Email.status', operator: 'eq', value: 'active' }, NDE = { field: 'dnd_settings.Email.status', operator: 'not_eq', value: 'active' };
  const INV = { field: 'valid_email', operator: 'eq', value: false }, NINV = { field: 'valid_email', operator: 'not_eq', value: false };
  const DND = { field: 'dnd', operator: 'eq', value: true }, NDND = { field: 'dnd', operator: 'not_eq', value: true };
  list = { total: await count([]), can_email: await count([E, NDE, NINV, NDND]), email_dnd: await count([E, DE]),
    invalid_email: await count([E, INV]), invalid_and_dnd: await count([DE, INV]), no_email: await count([NOE]), dnd_all: await count([DND]),
    valid_checked: await count([{ field: 'valid_email', operator: 'eq', value: true }]) };

  // ---- 7b. live automations: email steps, their senders (domain only) and delivery in the last 7 days
  const d7from = addDays(today, -7);
  const span = (a, b) => ({ startDate: etMidnight(a).toISOString(), endDate: new Date(etMidnight(addDays(b, 1)) - 1).toISOString() });
  const wagg = (id, a, b) => get(B + 'conversations-reporting/emails/aggregate', { locationId: LOC, provider: 'leadconnector', source: 'workflow', sourceId: id, ...span(a, b) }).then(pick);
  automations = [];
  const live = wfs.filter(x => x.status === 'published');
  for (let i = 0; i < live.length; i += 6) {
    await Promise.all(live.slice(i, i + 6).map(async x => {
      const det = await safe(() => get(B + 'workflow/' + LOC + '/' + x.id));
      const tpl = (det && det.workflowData && det.workflowData.templates) || [];
      const em = tpl.filter(t => t.type === 'email');
      const a = { name: clean(x.name), status: x.status, updated_at: x.updatedAt || null, email_steps: det ? em.length : null,
        senders: em.map(t => ({ step: clean(t.name), from_domain: fromDomain(t.attributes && t.attributes.from_email) })) };
      if (em.length) {
        const w7 = await safe(() => wagg(x.id, d7from, yday));
        const wy = await safe(() => wagg(x.id, yday, yday));
        a.d7 = w7 && { total: w7.total, delivered: w7.delivered, failed: w7.failed };
        a.yday = wy && { total: wy.total, delivered: wy.delivered, failed: wy.failed };
        if (w7 && w7.total > 0 && w7.delivered === 0) {     // when did it last deliver? look back day by day, up to 21 days
          a.last_delivered = null;
          for (let k = 8; k <= 21 && a.last_delivered === null; k++) {
            const d = addDays(today, -k); const r = await safe(() => wagg(x.id, d, d));
            if (r && r.delivered > 0) a.last_delivered = d;
          }
          a.first_zero = a.last_delivered ? addDays(a.last_delivered, 1) : null;
        }
      }
      automations.push(a);
    }));
  }
  automations.sort((a, b) => a.name < b.name ? -1 : 1);

  // ---- 8. the warm-up workflow's status
  const w = wfs.find(x => x.id === WARMUP.id);
  // contacts in it now: the same read GHL's workflow list makes for its "Total enrolled" / "Active enrolled" columns (active = total - finished)
  const es = await safe(() => get(B + 'workflows/status/search/enroll-stats-cache', { workflowIds: [WARMUP.id], locationId: LOC }));
  const e1 = Array.isArray(es) ? es.find(x => x.workflowId === WARMUP.id) : null;
  const enrolled = e1 ? { total: e1.total || 0, finished: e1.finished || 0, active: Math.max(0, (e1.total || 0) - (e1.finished || 0)), read_at: now.toISOString() } : null;
  warmup = { name: WARMUP.name, status: w ? w.status : null, changed_at: w ? w.updatedAt : null, days: warm, enrolled };

  } else warmup = { name: WARMUP.name, days: warm };

  const out = { v: 2, mode: BF ? 'backfill' : 'daily', read_at: now.toISOString(), tz: TZ, today, location_ok: true, days, warmup, sends, failed_reasons: reasons, bounces, bounces_by_day, sending, postmaster, list, automations, errors: errors.slice(0, 10) };
  const json = JSON.stringify(out);
  const block = json + '\n#check ' + (await sha(json)).slice(0, 12);
  window.__nbrkpi = block;
  const sink = window.__NBRKPI_SINK;
  if (sink && /^http:\/\/127\.0\.0\.1:\d+\/nbr-kpi\/[A-Za-z0-9]+$/.test(sink)) {   // this Mac only
    const r = await fetch(sink, { method: 'POST', headers: { 'Content-Type': 'text/plain' }, body: block }).then(x => x.status).catch(e => 'error ' + e);
    return 'NBR-KPI-READ-DONE sent=' + r + ' bytes=' + block.length + ' errors=' + out.errors.length;
  }
  return 'NBR-KPI-READ-DONE kept-in-page bytes=' + block.length + ' errors=' + out.errors.length;
})();
