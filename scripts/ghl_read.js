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
  const POST_OK = [B + 'email-isv/feature/bounce-classification/get-data-v2', S + 'contacts/search/count', S + 'contacts/search'];   // contacts/search: read-only search (campaign group tags; IDs stay in this tab)

  const fail = (m) => 'NBR-KPI-READ-STOPPED: ' + m;
  if (location.hostname !== 'app.gohighlevel.com') return fail('not app.gohighlevel.com');
  if (!location.pathname.includes('/location/' + LOC + '/')) return fail('the URL is not the NBR location');
  // the sidebar with the sub-account name can take a few seconds to draw: wait up to 20 s before giving up
  for (let i = 0; i < 40 && !document.body.innerText.includes('Natural Beaded Rows (NBR)'); i++) await new Promise(r => setTimeout(r, 500));
  if (!document.body.innerText.includes('Natural Beaded Rows (NBR)')) return fail('"Natural Beaded Rows (NBR)" is not on screen (waited 20 s)');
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
  async function getV(url, params, version) { await guard(url, params); return (await http.get(url, { params, headers: { Version: version } })).data; }   // services endpoints that want GHL's API version header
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

  let sending = null, list = null, automations = null, warmup = null, watch = null;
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
  const wplan = [];   // section 10: plan summary of every published workflow with email steps (no contact data)
  const live = wfs.filter(x => x.status === 'published');
  for (let i = 0; i < live.length; i += 6) {
    await Promise.all(live.slice(i, i + 6).map(async x => {
      const det = await safe(() => get(B + 'workflow/' + LOC + '/' + x.id));
      const tpl = (det && det.workflowData && det.workflowData.templates) || [];
      const em = tpl.filter(t => t.type === 'email');
      if (det && em.length) {
        const dates = [...new Set(tpl.filter(t => t.type === 'wait' && t.attributes && t.attributes.type === 'specific_date' && t.attributes.specificDate)
          .map(t => t.attributes.specificDate))].sort();
        wplan.push({ id: x.id, name: clean(x.name), version: x.version ?? null, created_at: x.createdAt || null, updated_at: x.updatedAt || null,
          email_steps: em.length, drips: tpl.filter(t => t.type === 'drip').length, dates,
          from_name: clean((em[0].attributes || {}).from_name || ''), sent_7d: null });
      }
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

  // ---- 10. Campaigns page "Needs a look": email sends that may be campaigns not yet on the page (names and totals only).
  // (a) GHL email campaigns / bulk emails (not drafts) scheduled, sent or edited in the last 7 or next 14 days;
  // (b) every published workflow with email steps: its fixed-date waits, drips, sender name, contacts in it, emails in 7 days.
  // scripts/campaigns_build.py decides what to show (config.json -> campaigns.watch.ignore, campaigns already tracked).
  if (!BF) {
    const lo = etMidnight(addDays(today, -7)).getTime(), hi = etMidnight(addDays(today, 15)).getTime();
    const bulk = [];
    for (const c of camps) {
      if (c.deleted || c.archived || c.status === 'draft' || c.emailStatus === 'draft') continue;
      const ts = [c.dateScheduled, c.nextProcessingOn, c.updatedAt, c.lastUpdatedAt].map(tms).filter(t => t >= lo && t < hi);
      if (!ts.length) continue;
      let b = null;
      if (c.bulkRequestId) b = await safe(() => get(B + 'bulk-actions/request/' + c.bulkRequestId + '/').then(r => r.bulkRequest));
      const at = (b && b.sprintSchedule && tms(b.sprintSchedule.startAt)) || tms(c.dateScheduled) || tms(c.nextProcessingOn) || Math.max(...ts);
      const from = String((b && b.opSpecs && b.opSpecs.from) || '').split('<')[0];
      bulk.push({ name: clean(c.name), status: c.emailStatus || c.status || null, type: c.campaignType || null, at: new Date(at).toISOString(),
        updated_at: c.updatedAt || c.lastUpdatedAt || null, audience: (b && (b.totalCount || b.total)) || c.totalCount || null, from_name: clean(from) });
    }
    // emails each one sent in the last 7 days INCLUDING today, and contacts in it (one workflow per call: GHL refuses a long list)
    await pool(wplan, 6, async w => {
      const r = await safe(() => wagg(w.id, addDays(today, -6), today));
      w.sent_7d = r ? r.total : null;
      const es = await safe(() => get(B + 'workflows/status/search/enroll-stats-cache', { workflowIds: [w.id], locationId: LOC }));
      const e = Array.isArray(es) ? es.find(x => x.workflowId === w.id) : null;
      w.in_now = e ? Math.max(0, (e.total || 0) - (e.finished || 0)) : null; w.enrolled = e ? e.total || 0 : null;
    });
    watch = { read_at: now.toISOString(), bulk, workflows: wplan };
  }

  // ---- 8. the warm-up workflow's status
  const w = wfs.find(x => x.id === WARMUP.id);
  // contacts in it now: the same read GHL's workflow list makes for its "Total enrolled" / "Active enrolled" columns (active = total - finished)
  const es = await safe(() => get(B + 'workflows/status/search/enroll-stats-cache', { workflowIds: [WARMUP.id], locationId: LOC }));
  const e1 = Array.isArray(es) ? es.find(x => x.workflowId === WARMUP.id) : null;
  const enrolled = e1 ? { total: e1.total || 0, finished: e1.finished || 0, active: Math.max(0, (e1.total || 0) - (e1.finished || 0)), read_at: now.toISOString() } : null;
  warmup = { name: WARMUP.name, status: w ? w.status : null, changed_at: w ? w.updatedAt : null, days: warm, enrolled };

  } else warmup = { name: WARMUP.name, days: warm };

  // ---- 9. Campaigns page (campaigns.html): per-campaign email numbers, read-only, totals only.
  // The list of active campaigns comes from config.json → campaigns (served by scripts/receive.py as campaigns.json).
  // Email steps are read from the workflow itself, in builder order, and matched by step ID (never by subject).
  // Contact IDs are used only inside this tab (to count tags and applications among the campaign's contacts); they never leave it.
  let campaigns = null;
  if (!BF) {
    let CC = window.__NBRKPI_CAMPAIGNS || null;
    if (!CC && window.__NBRKPI_SINK) CC = await safe(() => fetch(window.__NBRKPI_SINK + '/campaigns.json').then(r => r.ok ? r.json() : null));
    if (CC && Array.isArray(CC.list)) {
      campaigns = {};
      const etAt = (s) => { const [d, hm] = s.split('T'); const [h, m] = hm.split(':').map(Number); return new Date(etMidnight(d).getTime() + (h * 60 + m) * 60000); };
      const wagg2 = (id, extra, a, b) => get(B + 'conversations-reporting/emails/aggregate', { locationId: LOC, provider: 'leadconnector', source: 'workflow', sourceId: id, ...extra, startDate: a.toISOString(), endDate: b.toISOString() }).then(pick);
      const slim = (x) => x && { tried: x.total, sent: x.accepted, delivered: x.delivered, opened: x.opened, clicked: x.clicked, unsub: x.unsubscribed,
        complaints: x.complained, hard: x.hard, soft: x.soft, blocked: x.blocks, failed: x.failed };
      for (const c of CC.list) {
        const R = { key: c.key, read_at: now.toISOString(), ok: false };
        campaigns[c.key] = R;
        const det = await safe(() => get(B + 'workflow/' + LOC + '/' + c.workflow_id));
        if (!det || !det.workflowData) { R.error = 'workflow not readable'; continue; }
        const tpl = det.workflowData.templates || [];
        R.workflow = { status: det.status || null, version: det.version ?? null, updated_at: det.updatedAt || null, name: clean(det.name) };
        const order = tpl.map(t => t.id);
        const steps = tpl.filter(t => t.type === 'email').map(t => {
          const i = order.indexOf(t.id); let pi = i - 1; while (pi > 0 && tpl[pi].type === 'if_else') pi--;   // an If/Else may sit between the drip and the email
          const prev = tpl[pi], drip = prev && prev.type === 'drip' ? prev.attributes || {} : null;
          return { step_id: t.id, idx: i, name: clean(t.name), drip: drip ? { size: drip.batchSize || null, every_h: drip.interval ? (drip.interval.timeUnit === 'minutes' ? drip.interval.value / 60 : drip.interval.timeUnit === 'days' ? drip.interval.value * 24 : drip.interval.value) : null } : null };
        });
        // contacts in it now (same numbers as GHL's workflow list) and where each one is (same read as the builder's step counts)
        const es = await safe(() => get(B + 'workflows/status/search/enroll-stats-cache', { workflowIds: [c.workflow_id], locationId: LOC }));
        const e1 = Array.isArray(es) ? es.find(x => x.workflowId === c.workflow_id) : null;
        R.enrolled = e1 ? { total: e1.total || 0, finished: e1.finished || 0 } : null;
        const st = await safe(() => get(B + 'workflows/status/search/workflow-with-filter', { workflowId: c.workflow_id, locationId: LOC }));
        const rows = (st && st.statuses) || [];
        R.status_rows = rows.length; R.status_count = st ? (st.count ?? rows.length) : null;
        const ids = new Set(rows.map(s => s.contactId).filter(Boolean));
        const active = rows.filter(s => s.status !== 'finished');
        R.where = {};
        for (const s of active) { const k = s.currentStepId || 'none'; R.where[k] = (R.where[k] || 0) + 1; }
        // a workflow that splits by tag (c.branches): a contact waits only for the emails its own branch leads to
        const nextOf = Object.fromEntries(tpl.map(t => [t.id, [].concat(t.next || [])])), leads = {};
        const reach = (from) => { if (leads[from]) return leads[from]; const seen = new Set(), q = [from]; while (q.length) { const x = q.pop(); if (!x || seen.has(x)) continue; seen.add(x); q.push(...(nextOf[x] || [])); } return leads[from] = seen; };
        const ahead = (cur, e) => order.indexOf(cur) > -1 && (c.branches ? reach(cur).has(e.step_id) : order.indexOf(cur) <= e.idx);
        // waiting for email k = active and not yet past that email's step
        R.waiting = Object.fromEntries(steps.map(e => [e.step_id, active.filter(s => ahead(s.currentStepId, e)).length]));
        // next sends: the queued times of contacts who are at (or waiting for) the next email
        const fut = {};
        for (const s of active) {
          const t = s.executeOn && new Date(s.executeOn); if (!t || t < now) continue;
          const nx = steps.find(e => c.branches ? ahead(s.currentStepId, e) : order.indexOf(s.currentStepId) <= e.idx); if (!nx) continue;
          const k = nx.step_id + '|' + t.toISOString().slice(0, 16); fut[k] = (fut[k] || 0) + 1;
        }
        R.queued = Object.entries(fut).map(([k, n]) => ({ step_id: k.split('|')[0], at: k.split('|')[1] + ':00.000Z', contacts: n })).sort((a, b) => a.at < b.at ? -1 : 1).slice(0, 30);
        // why people left early: tags among the campaign's contacts (count only, 100 IDs per search)
        const cnt = (f) => post(S + 'contacts/search/count', { locationId: LOC, filters: [{ group: 'AND', filters: f }] }).then(r => r.count);
        const idl = [...ids], tagCount = async (f) => { let n = 0; for (let i = 0; i < idl.length; i += 100) { const r = await cnt([{ field: 'id', operator: 'eq', value: idl.slice(i, i + 100) }, ...f]); if (r == null) return null; n += r; } return n; };
        const T = c.exit_tags || {};
        R.left = {};
        for (const [k, tag] of Object.entries(T)) R.left[k] = await safe(() => tagCount([{ field: 'tags', operator: 'eq', value: tag }]));
        R.left.dnd = await safe(() => tagCount([{ field: 'dnd_settings.Email.status', operator: 'eq', value: 'active' }]));
        // per email: whole campaign, per ET day, per drip batch (by send time)
        const start = etMidnight(c.start), endAll = new Date(Math.max(now.getTime(), start.getTime()));
        const cdays = []; for (let d = c.start; d <= today && d <= addDays(c.end, 2); d = addDays(d, 1)) cdays.push(d);
        R.emails = [];
        for (let k = 0; k < steps.length; k++) {
          const e = steps[k], conf = (c.emails || [])[k] || {};
          const E = { step_id: e.step_id, n: k + 1, name: e.name, drip: e.drip, send_at: conf.send_at || null };
          E.total = slim(await safe(() => wagg2(c.workflow_id, { subSourceId: e.step_id }, start, endAll)));
          E.by_day = {};
          if (E.total && E.total.tried) await pool(cdays, 4, async d => { const r = await safe(() => wagg2(c.workflow_id, { subSourceId: e.step_id }, etMidnight(d), new Date(etMidnight(addDays(d, 1)) - 1))); if (r) E.by_day[d] = slim(r); });
          if (conf.send_at && e.drip && e.drip.size && e.drip.every_h) {
            const t0 = etAt(conf.send_at), stepMs = e.drip.every_h * 3600000;
            const nb = Math.max(1, Math.ceil((((E.total && E.total.tried) || 0) + (R.waiting[e.step_id] || 0)) / e.drip.size));
            E.batches = [];
            for (let b = 0; b < nb; b++) {
              const a = new Date(t0.getTime() + b * stepMs - 10 * 60000), z = b === nb - 1 ? new Date(a.getTime() + 3 * 86400000) : new Date(a.getTime() + stepMs);
              const x = a > now ? null : slim(await safe(() => wagg2(c.workflow_id, { subSourceId: e.step_id }, a, z)));
              E.batches.push({ n: b + 1, at: new Date(t0.getTime() + b * stepMs).toISOString(), stats: x });
            }
          }
          R.emails.push(E);
        }
        // applications (survey submissions) since the campaign start, and how many came from the campaign's contacts
        if (c.survey && c.survey.id) {
          const subs = [];
          for (let page = 1; page <= 20; page++) {
            const r = await safe(() => get(S + 'surveys/submissions', { locationId: LOC, surveyId: c.survey.id, limit: 100, page }));
            const xs = (r && r.submissions) || []; subs.push(...xs.filter(x => !x.surveyId || x.surveyId === c.survey.id));
            if (!r) { subs.length = 0; R.apps_error = 'survey not readable'; break; }
            if (xs.length < 100) break;
          }
          if (!R.apps_error) {
            const since = etMidnight(c.survey.since || c.start);
            const mine = subs.filter(x => x.createdAt && new Date(x.createdAt) >= since);
            const by_day = {}; for (const x of mine) { const d = etDate(new Date(x.createdAt)); by_day[d] = (by_day[d] || 0) + 1; }
            const people = new Set(mine.map(x => x.contactId).filter(Boolean));
            R.apps = { total: mine.length, people: people.size, from_campaign: [...people].filter(p => ids.has(p)).length, by_day };
          }
        }
        // ---- rows: true (ISLA Wigs): every email record of the campaign's workflows -> counts per email, group (tag), provider,
        // drip batch and day, unique contacts emailed, Gmail block reasons, form applications. Contact IDs never leave this tab.
        if (c.rows) {
          const pre = c.workflow_prefix ? clean(c.workflow_prefix).toLowerCase() : null;
          // which campaign email each workflow sends: config.json email_workflows (by workflow ID) first, then "Email N" / "Emails N–M"
          // in the workflow's name. Every status is read, Draft too: a paused workflow's past sends still count.
          const mapN = {}; for (const [n, l] of Object.entries(c.email_workflows || {})) if (/^\d+$/.test(n)) for (const id of l) mapN[id] = Number(n);
          const isDel = w => w.deleted || w.status === 'deleted';
          const extra = (wfs || []).filter(w => w.id !== c.workflow_id && !isDel(w) && (mapN[w.id] || (pre && clean(w.name).toLowerCase().startsWith(pre))));
          const nOf = (w, k) => {   // k = the email step's place in its workflow (0 = first); 0 back = no email number found
            if (mapN[w.id]) return mapN[w.id];
            const m = /\bemails?\s*(\d+)(?:\s*(?:-|\u2013|\u2014|to|and|&)\s*(\d+))?/i.exec(w.name || ''); if (!m) return 0;
            const a = Number(m[1]), z = m[2] ? Number(m[2]) : a; return m[2] ? (a + k <= z ? a + k : 0) : a;
          };
          const WL = [{ id: c.workflow_id, name: R.workflow.name, status: R.workflow.status, steps: steps.map(e => e.step_id), tpl }];
          const missing = Object.keys(mapN).filter(id => !WL.some(w => w.id === id) && !extra.some(w => w.id === id));
          for (const w of extra) {
            const d2 = await safe(() => get(B + 'workflow/' + LOC + '/' + w.id));
            WL.push({ id: w.id, name: clean(w.name), status: w.status, version: d2 ? d2.version : null, tpl: (d2 && d2.workflowData && d2.workflowData.templates) || [], unread: !d2, steps: ((d2 && d2.workflowData && d2.workflowData.templates) || []).filter(t => t.type === 'email').map(t => t.id) });
          }
          const stepN = {}; for (const w of WL) w.steps.forEach((id, i) => { stepN[id] = nOf(w, i); });
          const allIds = new Set(ids);
          for (const w of WL.slice(1)) {
            const es2 = await safe(() => get(B + 'workflows/status/search/enroll-stats-cache', { workflowIds: [w.id], locationId: LOC }));
            const e2 = Array.isArray(es2) ? es2.find(x => x.workflowId === w.id) : null; w.enrolled = e2 ? { total: e2.total || 0, finished: e2.finished || 0 } : null;
            const st2 = await safe(() => get(B + 'workflows/status/search/workflow-with-filter', { workflowId: w.id, locationId: LOC }));
            for (const x of (st2 && st2.statuses) || []) if (x.contactId && x.status !== 'paused_due_to_draft_mode') allIds.add(x.contactId);
          }
          // where contacts are now, from the builder's own step counts (the status list stops at 20 to 100 rows), and what is still to send
          const queue = []; let stepsOk = true;
          for (const w of WL) {
            const cs = await safe(() => get(B + 'workflows/status/search/count-per-step', { workflowId: w.id, locationId: LOC }));
            if (!Array.isArray(cs)) { stepsOk = false; continue; }
            const ord = w.tpl.map(t => t.id); w.active = cs.reduce((n, x) => n + (x.total || 0), 0);
            for (const id of w.steps) {
              const i = ord.indexOf(id), before = w.tpl.slice(0, i);
              const n = cs.reduce((s, x) => { const k = ord.indexOf(x.currentStepId); return s + (k > -1 && k <= i ? x.total || 0 : 0); }, 0);
              const dr = before.filter(t => t.type === 'drip').pop(), da = (dr && dr.attributes) || {}, iv = da.interval;
              const wt = before.filter(t => t.type === 'wait' && t.attributes && t.attributes.specificDate).pop(), a = (wt && wt.attributes) || null;
              let at = null;   // the fixed-date wait before this email, New York time
              if (a) { const h = (Number(a.specificTimeHour) || 0) % 12 + (a.specificTimePeriod === 'PM' ? 12 : 0); at = a.specificDate.slice(0, 10) + 'T' + String(h).padStart(2, '0') + ':' + String(a.specificTimeMinute || 0).padStart(2, '0'); }
              queue.push({ n: stepN[id], workflow_id: w.id, status: w.status, subject: clean((w.tpl[i].attributes || {}).subject), waiting: n, wait_until: at,
                drip: dr ? { size: da.batchSize || null, every_h: iv ? (iv.timeUnit === 'minutes' ? iv.value / 60 : iv.timeUnit === 'days' ? iv.value * 24 : iv.value) : null } : null });
            }
          }
          // every email record (GHL pages stop at 10,000: split the time window until each part fits)
          const recs = [];
          const win = async (wid, a, b) => {
            const p = { locationId: LOC, source: 'workflow', sourceId: wid, startDate: new Date(a).toISOString(), endDate: new Date(b - 1).toISOString() };
            const r0 = await get(B + 'conversations-reporting/emails', { ...p, limit: 1, skip: 0 });
            if ((r0.total || 0) > 9000 && b - a > 60000) { const m = a + Math.floor((b - a) / 2); await win(wid, a, m); await win(wid, m, b); return; }
            for (let k = 0; k < (r0.total || 0); k += 1000) { const r = await get(B + 'conversations-reporting/emails', { ...p, limit: 1000, skip: k }); const xs = r.results || []; recs.push(...xs); if (xs.length < 1000) break; }
          };
          let rowsOk = true;
          for (const w of WL) { try { await win(w.id, start.getTime(), now.getTime() + 60000); } catch (e) { rowsOk = false; errors.push('rows ' + String(e && e.message || e).slice(0, 60)); } }
          for (const x of recs) if (x.contactId) allIds.add(x.contactId);
          // groups: known tags + any tag matching the pattern that campaign contacts carry
          const G = c.groups || {}, re = G.pattern ? new RegExp(G.pattern) : null;
          let tagNames = [...(G.tags || [])];
          if (re) { const lt = await safe(() => getV(S + 'locations/' + LOC + '/tags', {}, '2021-07-28').then(r => (r.tags || []).map(t => t.name)), []);
            for (const t of lt || []) if (re.test(t) && !tagNames.includes(t)) tagNames.push(t); }
          const groupOf = {}, gsize = {}; let overlap = 0;
          for (const tag of tagNames) {
            let got = 0;
            for (let page = 1; page <= 40; page++) {
              const r = await safe(() => post(S + 'contacts/search', { locationId: LOC, page, pageLimit: 500, filters: [{ field: 'tags', operator: 'eq', value: tag }] }));
              const cs = (r && r.contacts) || [];
              for (const x of cs) if (allIds.has(x.id)) { if (groupOf[x.id]) overlap++; else { groupOf[x.id] = tag; got++; } }
              if (cs.length < 500) break;
            }
            if (got) gsize[tag] = got;
          }
          // why people left early, over everyone this campaign reached (not just the short status list)
          { const all = [...allIds], tagAll = async (f) => { let n = 0; for (let i = 0; i < all.length; i += 100) { const r = await cnt([{ field: 'id', operator: 'eq', value: all.slice(i, i + 100) }, f]); if (r == null) return null; n += r; } return n; };
            for (const [k, tag] of Object.entries(T)) R.left[k] = await safe(() => tagAll({ field: 'tags', operator: 'eq', value: tag }));
            R.left.dnd = await safe(() => tagAll({ field: 'dnd_settings.Email.status', operator: 'eq', value: 'active' })); }
          const none = G.none_label || 'No group tag';
          for (const id of allIds) if (!groupOf[id]) { gsize[none] = (gsize[none] || 0) + 1; }
          const provOf = (x) => { const d = String(x.metaRecipientDomainName || String(x.email || '').split('@')[1] || '').toLowerCase();
            return /^(gmail|googlemail)\./.test(d) ? 'Gmail' : /^(yahoo|ymail|rocketmail)\./.test(d) ? 'Yahoo' : /^(aol|aim|verizon)\./.test(d) ? 'AOL' : 'Other'; };
          const z = () => ({ tried: 0, sent: 0, delivered: 0, opened: 0, clicked: 0, unsub: 0, complaints: 0, hard: 0, soft: 0, blocked: 0, failed: 0 });
          const put = (t, x) => { const bl = x.eventsEspIspBlocked > 0, hd = !bl && x.eventsPermanentFail > 0;
            t.tried++; if (x.eventsAccepted > 0) t.sent++; if (x.eventsDelivered > 0) t.delivered++; if (x.eventsOpened > 0) t.opened++; if (x.eventsClicked > 0) t.clicked++;
            if (x.eventsUnsubscribed > 0) t.unsub++; if (x.eventsComplained > 0) t.complaints++; if (bl) t.blocked++; if (hd) t.hard++; if (!bl && !hd && x.eventsTemporaryFail > 0) t.soft++;
            if (x.eventsFailed > 0 && !(x.eventsAccepted > 0)) t.failed++; };
          const RW = { ok: rowsOk && !WL.some(w => w.unread), queue, steps_ok: stepsOk, missing, unmatched: WL.filter(w => w.steps.some(id => !stepN[id])).map(w => clean(w.name)), read_at: now.toISOString(), records: recs.length, workflows: WL.map(w => ({ id: w.id, name: w.name, status: w.status, emails: w.steps.length, email_numbers: [...new Set(w.steps.map(id => stepN[id]))], enrolled: w.enrolled || null, active: w.active || 0 })),
            group_sizes: gsize, group_overlap: overlap, emails: {}, unique: { total: 0, by_day: {} }, gmail: { blocks: 0, checked: 0, low_rep: 0, low_rep_at: [] } };
          const seen = new Set(), byEmail = {};
          recs.sort((a, b) => (a.createdAt || '') < (b.createdAt || '') ? -1 : 1);
          for (const x of recs) {
            if (x.messageDirection && x.messageDirection !== 'outbound') continue;
            const sid = String(x.campaignStepId || '').replace(/^workflow_/, ''), n = stepN[sid] || 0, d = etDate(new Date(x.createdAt));
            const E = RW.emails[n] || (RW.emails[n] = { total: z(), by_day: {}, groups: {}, providers: {}, batches: [] });
            const g = groupOf[x.contactId] || none, pv = provOf(x);
            put(E.total, x); put(E.by_day[d] || (E.by_day[d] = z()), x);
            const gg = E.groups[g] || (E.groups[g] = {}); put(gg[d] || (gg[d] = z()), x);
            const pp = E.providers[pv] || (E.providers[pv] = {}); put(pp[d] || (pp[d] = z()), x);
            // drip batches: records more than 20 minutes apart start a new batch
            const t = new Date(x.createdAt).getTime(), bk = n + '|' + sid, L = byEmail[bk];
            if (!L || t - L.last > 20 * 60000) { const b = { at: new Date(t).toISOString(), stats: z(), groups: {}, providers: {} }; E.batches.push(b); byEmail[bk] = { b, last: t }; }
            const B1 = byEmail[bk].b; byEmail[bk].last = t; put(B1.stats, x); B1.groups[g] = (B1.groups[g] || 0) + 1; B1.providers[pv] = (B1.providers[pv] || 0) + 1;
            const U = RW.unique.by_day[d] || (RW.unique.by_day[d] = { sent: 0, new: 0 }); U.sent++;
            if (x.contactId && !seen.has(x.contactId)) { seen.add(x.contactId); U.new++; }
            if (x.eventsEspIspBlocked > 0 && pv === 'Gmail') { RW.gmail.blocks++; (RW._gb = RW._gb || []).push(x); }
          }
          RW.unique.total = seen.size;
          // Gmail blocks: GHL's own reason text (low domain reputation?), newest 20
          for (const x of (RW._gb || []).slice(-20)) {
            const m = await safe(() => getV(S + 'conversations/messages/email/' + x.id, {}, '2021-04-15'));
            const why = String((m && m.emailMessage && (typeof m.emailMessage.error === 'string' ? m.emailMessage.error : JSON.stringify(m.emailMessage.error || ''))) || '');
            RW.gmail.checked++; if (/reputation/i.test(why)) { RW.gmail.low_rep++; RW.gmail.low_rep_at.push(x.createdAt); }
          }
          delete RW._gb;
          // applications: a GHL form, since c.survey.since; from campaign contacts = in a campaign workflow or tagged campaign_tag
          if (c.survey && c.survey.form_id) {
            const subs = []; let bad = false;
            for (let page = 1; page <= 20; page++) {
              const r = await safe(() => getV(S + 'forms/submissions', { locationId: LOC, formId: c.survey.form_id, limit: 100, page, startAt: c.survey.since || c.start, endAt: addDays(today, 1) }, '2021-07-28'));
              if (!r) { bad = true; break; }
              const xs = r.submissions || []; subs.push(...xs.filter(x => x.formId === c.survey.form_id)); if (xs.length < 100) break;
            }
            if (bad) R.apps_error = 'form not readable';
            else {
              const since = etMidnight(c.survey.since || c.start), mine = subs.filter(x => x.createdAt && new Date(x.createdAt) >= since);
              const by_day = {}; for (const x of mine) { const d = etDate(new Date(x.createdAt)); by_day[d] = (by_day[d] || 0) + 1; }
              const people = [...new Set(mine.map(x => x.contactId).filter(Boolean))];
              const inWf = people.filter(p => allIds.has(p)), rest = people.filter(p => !allIds.has(p));
              let tagged = 0;
              if (c.survey.campaign_tag && rest.length) for (let i = 0; i < rest.length; i += 100) tagged += (await safe(() => cnt([{ field: 'id', operator: 'eq', value: rest.slice(i, i + 100) }, { field: 'tags', operator: 'eq', value: c.survey.campaign_tag }]))) || 0;
              R.apps = { total: mine.length, people: people.length, from_campaign: inWf.length + tagged, by_day };
            }
          }
          R.rows = RW;
        }
        R.ok = !c.rows || !!(R.rows && R.rows.ok && R.rows.steps_ok);   // a partial read never replaces the last good one
        if (!R.ok) R.error = 'some email records or step counts were not readable';
      }
    }
  }

  const out = { v: 2, mode: BF ? 'backfill' : 'daily', read_at: now.toISOString(), tz: TZ, today, location_ok: true, days, warmup, sends, failed_reasons: reasons, bounces, bounces_by_day, sending, postmaster, list, automations, campaigns, watch, errors: errors.slice(0, 10) };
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
