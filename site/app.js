/* Grid Radar front end. Plain JS, no build step. Data: data/items.json + data/meta.json (written hourly). */
(() => {
  const TABS = [
    { id: 'tenders', label: 'Tenders', key: '1', intro: 'Open bids and bid notices: TBCB RFPs (PFCCL, RECPDCL), CTUIL bidding calendar, POWERGRID and state utility tenders.' },
    { id: 'awards', label: 'Awards & Orders', key: '2', intro: 'Who won what: TBCB results, SPV handovers, and order wins disclosed by owners, EPC firms and equipment makers.' },
    { id: 'filings', label: 'Company Filings', key: '3', intro: 'Stock exchange filings of tracked companies: results, presentations, ratings, concalls. Routine filings are filtered out.' },
    { id: 'policy', label: 'Policy & Planning', key: '4', intro: 'What is coming next: CEA and NCT planning, CTUIL, CERC orders, Ministry of Power notices and PIB releases.' },
    { id: 'news', label: 'News', key: '5', intro: 'Other industry news about the grid and the companies we track.' },
    { id: 'companies', label: 'Companies', key: '6', intro: 'Every tracked company, grouped by its place in the chain. Open one to see all its tenders, orders, filings and news.' },
    { id: 'saved', label: '★ Saved', key: '7', intro: 'Items you saved with B or the star. Stored only in this browser.' },
  ];
  const TAB_LABEL = Object.fromEntries(TABS.map(t => [t.id, t.label]));
  const KV = ['765 kV+', '400 kV', '220 kV', '≤132 kV', 'HVDC'];
  const RANGES = [['7', '7 days'], ['30', '30 days'], ['90', '90 days'], ['all', 'All']];
  const PAGE = 120;

  const $ = s => document.querySelector(s);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const store = {
    get: (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
    set: (k, v) => localStorage.setItem(k, JSON.stringify(v)),
  };

  let ITEMS = [], META = null, CO = {}, SEG = {};
  const lastVisit = store.get('gr-last-visit', null);
  let saved = store.get('gr-saved', {});
  const st = {
    tab: 'tenders', company: null, q: '', seg: new Set(), kv: new Set(), kind: new Set(), scope: '', route: '', topic: '', range: '90',
    minVal: 0, hasCap: false, sort: 'new',
    onlyNew: false, sel: -1, shown: PAGE,
  };

  // ------------------------------------------------------------ helpers
  const when = it => it.published || it.first_seen;
  const fmtDay = d => {
    const ist = new Date(d.getTime() + 330 * 60000), now = new Date(Date.now() + 330 * 60000);
    const k = x => x.toISOString().slice(0, 10);
    const y = new Date(now.getTime() - 86400000);
    if (k(ist) === k(now)) return 'Today';
    if (k(ist) === k(y)) return 'Yesterday';
    return d.toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata', weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' });
  };
  const fmtTime = d => d.toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: 'numeric', minute: '2-digit' });
  const fmtAgo = iso => {
    if (!iso) return 'never';
    const m = Math.round((Date.now() - new Date(iso)) / 60000);
    if (m < 60) return m + ' min ago';
    if (m < 48 * 60) return Math.round(m / 60) + ' h ago';
    return Math.round(m / 1440) + ' days ago';
  };
  const money = cr => '₹' + cr.toLocaleString('en-IN', { maximumFractionDigits: cr < 10 ? 1 : 0 }) + ' cr';
  const isNew = it => lastVisit && it.first_seen > lastVisit;
  const toast = msg => { const t = $('#toast'); t.textContent = msg; t.hidden = false; clearTimeout(toast.h); toast.h = setTimeout(() => t.hidden = true, 1600); };

  // ------------------------------------------------------------ filtering
  function matches(it, ignoreTab) {
    if (!ignoreTab) {
      if (st.tab === 'saved') { if (!saved[it.id]) return false; }
      else if (st.tab === 'companies') { if (!st.company || !(it.companies || []).includes(st.company)) return false; }
      else if (it.tab !== st.tab) return false;
    }
    if (st.range !== 'all') {
      const d = new Date(when(it));
      if (Date.now() - d > +st.range * 86400000) return false;
    }
    if (st.onlyNew && !isNew(it)) return false;
    if (st.seg.size && !(it.segments || []).some(s => st.seg.has(s))) return false;
    if (st.kv.size && !(it.kv || []).some(s => st.kv.has(s))) return false;
    if (st.scope && !(it.scope || []).includes(st.scope)) return false;
    if (st.route && !(it.route || []).includes(st.route)) return false;
    if (st.topic && !(it.topics || []).includes(st.topic)) return false;
    if (st.kind.size && !st.kind.has(it.kind)) return false;
    if (st.minVal && !((it.value_cr || 0) >= st.minVal)) return false;
    if (st.hasCap && !(it.cap || []).some(c => /MVA/.test(c))) return false;
    if (st.q) {
      const hay = (it.title + ' ' + (it.summary || '') + ' ' + it.publisher + ' ' + (it.companies || []).map(c => CO[c]?.name || '').join(' ')
        + ' ' + (it.states || []).join(' ') + ' ' + (it.topics || []).join(' ')).toLowerCase();
      if (!st.q.toLowerCase().split(/\s+/).filter(Boolean).every(w => hay.includes(w))) return false;
    }
    return true;
  }
  const filtered = () => {
    const list = (st.tab === 'saved' ? Object.values(saved) : ITEMS).filter(it => matches(it));
    if (st.sort === 'value') list.sort((a, b) => (b.value_cr || 0) - (a.value_cr || 0));
    return list;
  };

  // ------------------------------------------------------------ rendering
  function renderTabs() {
    const counts = {}, fresh = {};
    for (const it of ITEMS) {
      if (!matches(it, true)) continue;
      counts[it.tab] = (counts[it.tab] || 0) + 1;
      if (isNew(it)) fresh[it.tab] = (fresh[it.tab] || 0) + 1;
    }
    counts.saved = Object.keys(saved).length;
    counts.companies = META ? META.companies.length : 0;
    $('#tabs').innerHTML = TABS.map(t => `<button class="tab ${st.tab === t.id ? 'on' : ''}" data-tab="${t.id}" title="${esc(t.label)} (${t.key})">
      <kbd>${t.key}</kbd>${esc(t.label)}<span class="n">${counts[t.id] || 0}</span>${fresh[t.id] ? `<span class="new">${fresh[t.id]} new</span>` : ''}</button>`).join('');
    $('#tab-intro').textContent = TABS.find(t => t.id === st.tab).intro;
  }

  const open = new Set();
  const segName = id => (SEG[id] || '').replace(/ &.*| contractors| utilities/i, '');

  function chipsFor(it) {   // one line of smart chips: what, how much, how big, who
    const out = [];
    if (it.kind) out.push(`<span class="chip kind" data-f="kind" data-v="${esc(it.kind)}" title="Filter by ${esc(it.kind)}">${esc(it.kind)}</span>`);
    if (it.value_cr) out.push(`<span class="chip val" title="${it.v_approx ? 'Approximate (dollar figures converted at about ₹88/$, or the source says over/about). ' : ''}${it.v_annual ? 'Per year. ' : ''}Rupee value mentioned">${it.v_approx ? '~' : ''}${money(it.value_cr)}${it.v_annual ? '/yr' : ''}</span>`);
    for (const c of it.cap || []) out.push(`<span class="chip cap" title="Capacity">${esc(c)}</span>`);
    for (const k of (it.kv || []).filter(k => !(k === 'HVDC' && it.kind === 'HVDC'))) out.push(`<span class="chip kv" data-f="kv" data-v="${esc(k)}" title="Voltage">${esc(k)}</span>`);
    if (it.len) out.push(`<span class="chip cap" title="Length">${esc(it.len)}</span>`);
    for (const c of it.companies || []) {
      const co = CO[c]; if (!co) continue;
      out.push(`<a class="chip co" data-seg="${co.segment}" href="#company/${c}" title="${esc(SEG[co.segment] || '')}">${esc(co.name)}</a>`);
    }
    return out.join('');
  }

  function detailsHTML(it) {
    const rows = [];
    const add = (k, v) => { if (v) rows.push(`<dt>${esc(k)}</dt><dd>${v}</dd>`); };
    const summary = (it.summary || '').trim();
    const showSummary = !it.details && summary.length > 20 && !it.title.toLowerCase().includes(summary.slice(0, 40).toLowerCase());
    for (const [k, v] of it.details || []) add(k, esc(v.length > 400 ? v.slice(0, 400) + '…' : v));
    add('Companies', (it.companies || []).filter(c => CO[c]).map(c => `<a href="#company/${c}">${esc(CO[c].name)}</a> <span class="muted">(${esc(segName(CO[c].segment))})</span>`).join(', '));
    if (it.value_cr) add('Value mentioned', (it.v_approx ? 'about ' : '') + money(it.value_cr) + (it.v_annual ? ' per year' : ''));
    add('Capacity', esc((it.cap || []).join(', ')));
    add('Length', esc(it.len || ''));
    add('Tag', esc(it.kind || ''));
    const tag = (f, v) => `<span class="chip" data-f="${f}" data-v="${esc(v)}">${esc(v)}</span>`;
    add('Voltage', (it.kv || []).map(v => tag('kv', v)).join(' '));
    add('Scope', (it.scope || []).map(v => tag('scope', v)).join(' '));
    add('Route', (it.route || []).map(v => tag('route', v)).join(' '));
    add('Topics', (it.topics || []).map(v => tag('topic', v)).join(' '));
    add('States', (it.states || []).map(v => `<span class="chip" data-q="${esc(v)}">${esc(v)}</span>`).join(' '));
    add('Filing type', esc(it.category || ''));
    const d = new Date(when(it));
    add(it.published && it.dated_by !== 'first-seen' ? 'Published' : 'First seen', esc(fmtDay(d) + ', ' + fmtTime(d)) +
      (it.published && it.dated_by !== 'first-seen' ? '' : ' <span class="muted">(source shows no date)</span>'));
    add('Source', `<a href="${esc(it.url)}" target="_blank" rel="noopener">${esc(it.publisher)}</a>` +
      (it.xbrl_url ? ` · <a href="${esc(it.xbrl_url)}" target="_blank" rel="noopener">XBRL data</a>` : ''));
    add('Also covered by', (it.also || []).map(a => `<a href="${esc(a.url)}" target="_blank" rel="noopener">${esc(a.publisher)}</a>`).join(', '));
    add('Why it is in this tab', esc(whyTab(it)));
    return `<div class="desc">${showSummary ? `<p>${esc(summary.length > 600 ? summary.slice(0, 600) + '…' : summary)}</p>` : ''}<dl class="details">${rows.join('')}</dl></div>`;
  }

  function whyTab(it) {
    const src = (META.health[it.source] || {}).tab;
    if (it.tab === src) return 'Comes from a ' + (TAB_LABEL[src] || src) + ' source.';
    return { awards: 'Headline mentions an order, contract, win or award by a tracked company.',
             tenders: 'Headline mentions a tender, RFP or bid invitation.',
             policy: 'Headline mentions a regulator, planner or policy body (CEA, NCT, CERC, Ministry of Power).',
             filings: 'Exchange filing by a tracked company.', news: 'General news.' }[it.tab] || '';
  }

  const fmtDate = d => d.toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', year: 'numeric' });
  function dateHTML(it) {
    if (it.published && it.dated_by !== 'first-seen') {
      const d = new Date(it.published);
      const exact = it.dated_by !== 'link' && it.dated_by !== 'notice';   // dates read from a file name have no time
      return `<span class="pub" title="Date the source published it">Published ${fmtDate(d)}${exact ? ', ' + fmtTime(d) : ''}</span>`;
    }
    const f = new Date(it.first_seen);
    return `<span class="pub nodate" title="The source gives no date">Date not given</span><span class="dot">·</span><span title="When Grid Radar first found it">first seen ${fmtDate(f)}, ${fmtTime(f)}</span>`;
  }

  function itemHTML(it, idx, showTab) {
    const d = new Date(when(it));
    const isOpen = open.has(it.id);
    const pdfNote = it.xbrl_url && !it.pdf_found ? ' <span class="muted" title="NSE has no PDF for this filing yet; the title opens the company\'s NSE announcements page">(no PDF yet)</span>' : '';
    return `<article class="item ${isOpen ? 'open' : ''}" data-idx="${idx}" data-id="${it.id}">
      <div><a class="t" href="${esc(it.url)}" target="_blank" rel="noopener">${isNew(it) ? '<span class="isnew">NEW</span>' : ''}${esc(it.title)}</a>${pdfNote}</div>
      <div class="side"><button class="star ${saved[it.id] ? 'on' : ''}" data-star="${it.id}" title="Save (B)">${saved[it.id] ? '★' : '☆'}</button></div>
      <div class="meta">
        ${showTab ? `<span class="chip tabtag">${esc(TAB_LABEL[it.tab])}</span>` : ''}
        ${dateHTML(it)}
        ${chipsFor(it) ? '<span class="dot">·</span>' + chipsFor(it) : ''}
        <button class="toggle" data-toggle="${it.id}" title="Show / hide details (E)">${isOpen ? '▾ Hide details' : '▸ Details'}</button>
      </div>
      ${isOpen ? detailsHTML(it) : ''}
    </article>`;
  }

  function renderList(list, showTab) {
    if (!list.length) {
      return `<div class="empty">${st.tab === 'saved' ? 'Nothing saved yet. Press <kbd>B</kbd> on any item to save it.' :
        'No items match. Press <kbd>X</kbd> to clear filters' + (st.range !== 'all' ? ' or widen the date range.' : '.')}</div>`;
    }
    let html = '', day = null, open = false;
    list.slice(0, st.shown).forEach((it, i) => {
      const d = st.sort === 'value' ? 'Biggest value first' : fmtDay(new Date(when(it)));
      if (d !== day) { if (open) html += '</div>'; html += `<h2 class="day">${d}</h2><div class="list">`; open = true; day = d; }
      html += itemHTML(it, i, showTab);
    });
    if (open) html += '</div>';
    if (list.length > st.shown) html += `<button class="btn more" id="more">Show more (${list.length - st.shown} left)</button>`;
    return html;
  }

  function renderCompanies() {
    const bySeg = {};
    for (const c of META.companies) (bySeg[c.segment] ||= []).push(c);
    const q = st.q.toLowerCase();
    let html = '';
    for (const s of META.segments) {
      if (st.seg.size && !st.seg.has(s.id)) continue;
      const cos = (bySeg[s.id] || []).filter(c => !q || c.name.toLowerCase().includes(q) || (c.nse || '').toLowerCase().includes(q))
        .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name));
      if (!cos.length) continue;
      html += `<div class="seg-block"><h3><span class="swatch" style="background:var(--${s.id})"></span>${esc(s.label)} <span class="muted">(${cos.length})</span></h3><div class="cards">` +
        cos.map(c => `<button class="card" data-co="${c.id}"><b>${esc(c.name)}</b><span>${c.nse ? 'NSE: ' + esc(c.nse) + ' · ' : c.listed === false ? 'Unlisted · ' : ''}${c.count} item${c.count === 1 ? '' : 's'}</span></button>`).join('') +
        '</div></div>';
    }
    return html || '<div class="empty">No company matches.</div>';
  }

  function renderCompany() {
    const co = CO[st.company];
    if (!co) { st.company = null; return renderCompanies(); }
    const list = filtered();
    const byTab = {};
    for (const it of ITEMS) if ((it.companies || []).includes(co.id)) byTab[it.tab] = (byTab[it.tab] || 0) + 1;
    const gq = encodeURIComponent('"' + co.name + '"');
    const links = [
      co.nse ? `<a href="https://www.nseindia.com/get-quotes/equity?symbol=${encodeURIComponent(co.nse)}" target="_blank" rel="noopener">NSE</a>` : '',
      co.nse ? `<a href="https://www.screener.in/company/${encodeURIComponent(co.nse)}/" target="_blank" rel="noopener">Screener</a>` : '',
      `<a href="https://news.google.com/search?q=${gq}&hl=en-IN&gl=IN&ceid=IN:en" target="_blank" rel="noopener">Google News</a>`,
    ].filter(Boolean).join('');
    return `<button class="btn back" data-back>← All companies <kbd>Esc</kbd></button>
      <div class="co-head"><div><span class="muted">${esc(SEG[co.segment] || '')}</span><h2>${esc(co.name)}</h2></div><div class="co-links">${links}</div></div>
      <div class="stat-row">${['tenders', 'awards', 'filings', 'policy', 'news'].map(t => `<span class="stat" data-jump="${t}"><b>${byTab[t] || 0}</b>${esc(TAB_LABEL[t])}</span>`).join('')}</div>
      ${renderList(list, true)}`;
  }

  function renderFilters() {
    const kinds = [...new Set(ITEMS.map(i => i.kind).filter(Boolean))].sort();
    const chip = (f, v, label, on) => `<button class="fchip ${on ? 'on' : ''}" data-f="${f}" data-v="${esc(v)}">${esc(label)}</button>`;
    $('#filters').innerHTML = `
      <div class="fhead"><h2>Filters</h2><button class="icon-btn" data-closefilters>Close <kbd>Esc</kbd></button></div>
      <div class="fsec"><label>Sort</label><div>${chip('sort', 'new', 'Newest first', st.sort === 'new')}${chip('sort', 'value', 'Biggest ₹ first', st.sort === 'value')}</div></div>
      <div class="fsec"><label>Dates</label><div>${RANGES.map(([v, l]) => chip('range', v, l, st.range === v)).join('')}${lastVisit ? chip('onlyNew', '1', 'Only new since last visit', st.onlyNew) : ''}</div></div>
      <div class="fsec"><label>Value</label><div>${[[0, 'Any'], [100, '₹100 cr+'], [500, '₹500 cr+'], [1000, '₹1,000 cr+']].map(([v, l]) => chip('minVal', v, l, st.minVal === v)).join('')}</div></div>
      <div class="fsec"><label>Capacity</label><div>${chip('hasCap', '1', 'Has MVA (transformer capacity)', st.hasCap)}</div></div>
      <div class="fsec"><label>Tag</label><div>${kinds.map(k => chip('kind', k, k, st.kind.has(k))).join('')}</div></div>
      <div class="fsec"><label>Voltage</label><div>${KV.map(k => chip('kv', k, k, st.kv.has(k))).join('')}</div></div>
      <div class="fsec"><label>Company type</label><div>${META.segments.map(x => chip('seg', x.id, x.label, st.seg.has(x.id))).join('')}</div></div>
      <div class="fsec"><label>Scope</label><div>${chip('scope', '', 'All', !st.scope)}${chip('scope', 'ISTS', 'ISTS (inter-state)', st.scope === 'ISTS')}${chip('scope', 'State', 'State', st.scope === 'State')}</div></div>
      <div class="fsec"><label>Route</label><div>${chip('route', '', 'All', !st.route)}${chip('route', 'TBCB', 'TBCB', st.route === 'TBCB')}${chip('route', 'RTM', 'RTM', st.route === 'RTM')}</div></div>
      <div class="ffoot"><button class="btn" data-clear>Clear all <kbd>X</kbd></button><span class="muted">${filtered().length} items match</span></div>`;
    const act = [];
    if (st.sort === 'value') act.push(['sort', 'new', 'Biggest ₹ first']);
    st.kind.forEach(k => act.push(['kind', k, k]));
    if (st.minVal) act.push(['minVal', 0, '₹' + st.minVal.toLocaleString('en-IN') + ' cr+']);
    if (st.hasCap) act.push(['hasCap', '1', 'Has MVA']);
    st.seg.forEach(x => act.push(['seg', x, SEG[x]]));
    st.kv.forEach(k => act.push(['kv', k, k]));
    if (st.scope) act.push(['scope', '', st.scope]);
    if (st.route) act.push(['route', '', st.route]);
    if (st.topic) act.push(['topic', '', st.topic]);
    if (st.onlyNew) act.push(['onlyNew', '1', 'New only']);
    if (st.q) act.push(['q', '', '“' + st.q + '”']);
    const n = act.length;
    $('#btn-filters').innerHTML = `Filters${n ? ` <span class="fcount">${n}</span>` : ''} <kbd>F</kbd>`;
    $('#active-filters').innerHTML = n ? act.map(([f, v, l]) => `<button class="fchip on" data-f="${f}" data-v="${esc(v)}" data-remove="1">${esc(l)} ✕</button>`).join('') +
      '<button class="fchip" data-clear>Clear all <kbd>X</kbd></button>' : '';
  }

  function render(keepSel) {
    if (!META) return;
    renderTabs();
    renderFilters();
    let html;
    if (st.tab === 'companies') html = st.company ? renderCompany() : renderCompanies();
    else html = renderList(filtered(), st.tab === 'saved');
    $('#main').innerHTML = html;
    if (!keepSel) st.sel = -1;
    highlight(false);
  }

  // ------------------------------------------------------------ selection & actions
  const rows = () => [...document.querySelectorAll('#main .item, #main .card')];
  function highlight(scroll = true) {
    const r = rows();
    r.forEach((el, i) => el.classList.toggle('sel', i === st.sel));
    if (scroll && r[st.sel]) r[st.sel].scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }
  function move(d) {
    const r = rows(); if (!r.length) return;
    st.sel = Math.max(0, Math.min(r.length - 1, st.sel + d));
    if (st.sel === r.length - 1 && $('#more')) { st.shown += PAGE; render(true); }
    highlight();
  }
  const selected = () => rows()[st.sel];
  const findItem = id => ITEMS.find(i => i.id === id) || saved[id];
  function toggleFilters(show) {
    const open_ = show ?? $('#filters').hidden;
    $('#filters').hidden = !open_; $('#filters-backdrop').hidden = !open_;
  }
  function toggleOpen(id) { open.has(id) ? open.delete(id) : open.add(id); render(true); }
  function toggleSave(id) {
    const it = findItem(id); if (!it) return;
    if (saved[id]) { delete saved[id]; toast('Removed from saved'); } else { saved[id] = it; toast('Saved ★ (tab 7)'); }
    store.set('gr-saved', saved);
    render(true);
  }
  function setTab(id) {
    st.tab = id; st.shown = PAGE; if (id !== 'companies') st.company = null;
    location.hash = id === 'companies' && st.company ? 'company/' + st.company : id;
    render(); window.scrollTo({ top: 0 });
  }
  function openCompany(id) { st.tab = 'companies'; st.company = id; st.shown = PAGE; location.hash = 'company/' + id; render(); window.scrollTo({ top: 0 }); }
  function clearAll() { Object.assign(st, { q: '', seg: new Set(), kv: new Set(), kind: new Set(), scope: '', route: '', topic: '', onlyNew: false, range: '90', minVal: 0, hasCap: false, sort: 'new' }); $('#q').value = ''; render(); }
  function applyFilter(f, v, remove) {
    if (f === 'seg' || f === 'kv' || f === 'kind') { const s = st[f]; (s.has(v) || remove) ? s.delete(v) : s.add(v); }
    else if (f === 'minVal') st.minVal = remove ? 0 : +v;
    else if (f === 'hasCap') st.hasCap = remove ? false : !st.hasCap;
    else if (f === 'sort') st.sort = remove ? 'new' : v;
    else if (f === 'onlyNew') st.onlyNew = remove ? false : !st.onlyNew;
    else if (f === 'q') { st.q = ''; $('#q').value = ''; }
    else if (f === 'range') st.range = v;
    else st[f] = remove || st[f] === v ? '' : v;
    st.shown = PAGE; render();
  }
  const openModal = id => { document.querySelectorAll('.modal').forEach(m => m.hidden = true); $('#' + id).hidden = false; };
  const closeModals = () => { let was = false; document.querySelectorAll('.modal').forEach(m => { if (!m.hidden) was = true; m.hidden = true; }); return was; };

  function renderSources() {
    const h = META.health || {};
    const rowsH = Object.entries(h).sort((a, b) => (a[1].status === 'error') - (b[1].status === 'error') || a[1].name.localeCompare(b[1].name));
    $('#sources-body').innerHTML = `<table class="htable"><tr><th>Source</th><th>Tab</th><th>Status</th><th>Last run</th><th>Found / new</th></tr>` +
      rowsH.map(([id, s]) => `<tr><td>${esc(s.name)}</td><td>${esc(TAB_LABEL[s.tab] || s.tab)}</td>
        <td class="${s.status === 'ok' ? 'ok' : 'err'}">${s.status === 'ok' ? 'OK' : 'Failed'}${s.error ? `<div class="muted" style="font-weight:400">${esc(s.error)}</div>` : ''}</td>
        <td>${s.status === 'ok' ? fmtAgo(s.last_ok) : 'last OK ' + fmtAgo(s.last_ok)}</td><td>${s.fetched ?? '–'} / ${s.new ?? '–'}</td></tr>`).join('') + '</table>';
    openModal('sources');
  }

  // ------------------------------------------------------------ events
  document.addEventListener('click', e => {
    const t = e.target.closest('[data-closefilters],#filters-backdrop,[data-toggle],[data-tab],[data-star],[data-f],[data-clear],[data-co],[data-back],[data-jump],[data-close],[data-q],#more,#btn-help,#btn-filters,#btn-theme,#link-sources');
    if (!t) return;
    if (t.matches('a.chip.co')) return; // normal hash link
    e.preventDefault();
    if (t.id === 'filters-backdrop') toggleFilters(false);
    else if (t.dataset.toggle) toggleOpen(t.dataset.toggle);
    else if (t.dataset.tab) setTab(t.dataset.tab);
    else if (t.dataset.star) toggleSave(t.dataset.star);
    else if (t.dataset.clear !== undefined) clearAll();
    else if (t.dataset.f) { applyFilter(t.dataset.f, t.dataset.v ?? '', !!t.dataset.remove); }
    else if (t.dataset.q) { st.q = t.dataset.q; $('#q').value = st.q; render(); }
    else if (t.dataset.co) openCompany(t.dataset.co);
    else if (t.dataset.back !== undefined) { st.company = null; location.hash = 'companies'; render(); }
    else if (t.dataset.jump) { st.company = null; setTab(t.dataset.jump); }
    else if (t.dataset.close !== undefined) closeModals();
    else if (t.id === 'more') { st.shown += PAGE; render(true); }
    else if (t.id === 'btn-help') openModal('help');
    else if (t.id === 'btn-filters') toggleFilters();
    else if (t.dataset.closefilters !== undefined) toggleFilters(false);
    else if (t.id === 'btn-theme') cycleTheme();
    else if (t.id === 'link-sources') renderSources();
  });
  document.querySelectorAll('.modal').forEach(m => m.addEventListener('click', e => { if (e.target === m) closeModals(); }));
  document.addEventListener('change', e => { if (e.target.id === 'topic') { st.topic = e.target.value; render(); } });
  let qTimer;
  $('#q').addEventListener('input', e => { clearTimeout(qTimer); qTimer = setTimeout(() => { st.q = e.target.value.trim(); st.shown = PAGE; render(); }, 150); });

  function cycleTheme() {
    const order = ['auto', 'light', 'dark'];
    const next = order[(order.indexOf(document.documentElement.dataset.theme) + 1) % 3];
    document.documentElement.dataset.theme = next; localStorage.setItem('gr-theme', next); toast('Theme: ' + next);
  }

  document.addEventListener('keydown', e => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
    if (e.key === 'Escape') {
      if (closeModals()) return;
      if (!$('#filters').hidden) { toggleFilters(false); return; }
      if (typing) { document.activeElement.blur(); return; }
      if (st.tab === 'companies' && st.company) { st.company = null; location.hash = 'companies'; render(); return; }
      if (!$('#filters').hidden) { toggleFilters(false); return; }
      return;
    }
    if (typing) { if (e.key === 'Enter') document.activeElement.blur(); return; }
    const k = e.key.toLowerCase();
    const tab = TABS.find(t => t.key === e.key);
    if (tab) { e.preventDefault(); closeModals(); setTab(tab.id); return; }
    if (e.key === '/') { e.preventDefault(); closeModals(); $('#q').focus(); $('#q').select(); return; }
    if (e.key === '?') { e.preventDefault(); openModal('help'); return; }
    if (!$('#help').hidden || !$('#sources').hidden) return;
    const el = selected();
    switch (k) {
      case 'j': case 'arrowdown': e.preventDefault(); move(1); break;
      case 'k': case 'arrowup': e.preventDefault(); move(-1); break;
      case 'o': case 'enter':
        if (el?.dataset.co) openCompany(el.dataset.co);
        else if (el) { const a = el.querySelector('a.t'); if (a) window.open(a.href, '_blank', 'noopener'); }
        break;
      case 'b': if (el?.dataset.id) toggleSave(el.dataset.id); break;
      case 'e': case ' ': if (el?.dataset.id) { e.preventDefault(); toggleOpen(el.dataset.id); } break;
      case 'c': if (el?.dataset.id) { const it = findItem(el.dataset.id); if (it?.companies?.length) openCompany(it.companies[0]); else toast('No tracked company on this item'); } break;
      case 'f': toggleFilters(); break;
      case 'x': clearAll(); toast('Filters cleared'); break;
      case 'n': if (lastVisit) { st.onlyNew = !st.onlyNew; render(); toast(st.onlyNew ? 'Showing only new items' : 'Showing all items'); } else toast('First visit: everything is new'); break;
      case 's': renderSources(); break;
      case 't': cycleTheme(); break;
      case 'h': setTab('tenders'); break;
    }
  });

  function fromHash() {
    const h = decodeURIComponent(location.hash.slice(1));
    if (h.startsWith('company/')) { st.tab = 'companies'; st.company = h.slice(8); }
    else if (TABS.some(t => t.id === h)) { st.tab = h; if (h !== 'companies') st.company = null; else st.company = null; }
  }
  window.addEventListener('hashchange', () => { fromHash(); render(); });

  // ------------------------------------------------------------ load
  Promise.all([fetch('data/items.json', { cache: 'no-cache' }).then(r => r.json()), fetch('data/meta.json', { cache: 'no-cache' }).then(r => r.json())])
    .then(([items, meta]) => {
      ITEMS = items; META = meta;
      CO = Object.fromEntries(meta.companies.map(c => [c.id, c]));
      SEG = Object.fromEntries(meta.segments.map(s => [s.id, s.label]));
      const fails = Object.values(meta.health || {}).filter(s => s.status === 'error').length;
      $('#updated').innerHTML = `Updated ${fmtAgo(meta.last_run || meta.generated)} · ${items.length.toLocaleString('en-IN')} items in the last 180 days` +
        (fails ? ` · <a href="#" id="link-sources2">${fails} source${fails > 1 ? 's' : ''} failing</a>` : '');
      fromHash();
      if (/[?&]expand\b/.test(location.search)) items.forEach(i => open.add(i.id));
      render(); if (/[?&]filters\b/.test(location.search)) toggleFilters(true);
      // remember this visit (after a short delay so reloads keep the NEW badges)
      setTimeout(() => store.set('gr-last-visit', meta.generated), 60000);
      document.addEventListener('click', e => { if (e.target.id === 'link-sources2') { e.preventDefault(); renderSources(); } });
    })
    .catch(err => { $('#main').innerHTML = `<div class="empty">Could not load data (${esc(err.message)}). It appears after the first hourly run.</div>`; });
})();
