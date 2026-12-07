/* Renderização do relatório. Toda a matemática está em compute.js. */
(function () {
  'use strict';
  var C = window.Compute;
  var $ = function (id) { return document.getElementById(id); };
  var E = function (s) { return String(s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); };
  var nm = function (a, b) { return a.localeCompare(b, 'pt-BR'); };
  var EMPTY = '<div class="empty">Sem dados para os filtros selecionados.</div>';
  var POSCOL = { 'Líder 1': '#1E5E2B', 'Líder 2': '#7FB069', 'MD': '#0E7490', 'Violão': '#B45309', 'Guitarra': '#6D28D9', 'Baixo': '#2563EB', 'Bateria': '#A16207', 'Teclado': '#BE185D', 'Soprano': '#65A30D', 'Contralto': '#334155', 'Tenor': '#94A3B8' };
  var pcol = function (p) { return POSCOL[p] || '#64748B'; };
  var PRE = ['tudo', 'mes', '3m', 'ano'];
  var TOP_PEOPLE = 12, TOP_SONGS = 10;
  var DATA, F, M, sortState = {}, tableDraw = {}, detOpen = {};
  var curView = 'pes', showAllPeople = false, showAllSongs = false, activePreset = null;

  /* ---------- carga ---------- */
  function load() {
    $('status').className = 'status card';
    $('status').textContent = 'Carregando dados…';
    fetch('data.json', { cache: 'no-cache' })
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (d) {
        if (!d || !Array.isArray(d.sundays) || !d.sundays.length) throw new Error('data.json inválido');
        DATA = d; start();
      })
      .catch(function () {
        var s = $('status'); s.className = 'status card error';
        s.innerHTML = 'Não foi possível carregar os dados. <button type="button" id="retry">Tentar novamente</button>';
        $('retry').onclick = load;
      });
  }

  function start() {
    F = C.defaults(DATA);
    buildFilters();
    setupTabs();
    setView('pes');
    applyHash(true);
    syncControls();
    $('status').hidden = true; $('app').hidden = false;
    var g = DATA.generated_at ? DATA.generated_at.split('-').reverse().join('/') : '-';
    $('upd').textContent = 'Atualizado em ' + g + ' · Fonte: Planning Center';
    update(true);
    window.addEventListener('hashchange', function () { activePreset = null; applyHash(false); syncControls(); update(true); });
    setupTopbar();
  }

  /* ---------- filtros ---------- */
  function clearAll() { F = C.defaults(DATA); activePreset = null; syncControls(); update(); }
  function buildFilters() {
    var opts = DATA.sundays.map(function (s) { return '<option value="' + s.date + '">' + C.fmtFull(s.date) + '</option>'; }).join('');
    $('ffrom').innerHTML = opts; $('fto').innerHTML = opts;
    $('ffrom').onchange = function () { F.from = this.value; if (F.to < F.from) F.to = F.from; activePreset = null; syncControls(); update(); };
    $('fto').onchange = function () { F.to = this.value; if (F.from > F.to) F.from = F.to; activePreset = null; syncControls(); update(); };
    $('fpre').querySelectorAll('button').forEach(function (b) {
      b.onclick = function () { var r = C.preset(DATA, b.dataset.preset); F.from = r.from; F.to = r.to; activePreset = b.dataset.preset; syncControls(); update(); };
    });
    $('fteam').querySelectorAll('button').forEach(function (b) {
      b.onclick = function () { F.team = b.dataset.team; F.pos = F.pos.filter(function (p) { return C.positionsFor(DATA, F.team).indexOf(p) >= 0; }); syncControls(); update(); };
    });
    var t; $('fq').oninput = function () { var v = this.value; clearTimeout(t); t = setTimeout(function () { F.q = v; update(); }, 120); };
    $('fpend').onchange = function () { F.pend = this.checked; update(); };
    $('fclear').onclick = clearAll; $('fclear2').onclick = clearAll;
    $('ftoggle').onclick = function () {
      var open = !$('filters').classList.contains('open');
      $('filters').classList.toggle('open', open); this.setAttribute('aria-expanded', open);
    };
    function exp(btn, box) { btn.onclick = function () { var o = box.hidden; box.hidden = !o; btn.setAttribute('aria-expanded', o); }; }
    exp($('frbtn'), $('frange')); exp($('fpbtn'), $('fposbox'));
    $('fpos').onclick = function (e) {
      var b = e.target.closest('button'); if (!b) return;
      var p = b.dataset.pos, i = F.pos.indexOf(p);
      if (i >= 0) F.pos.splice(i, 1); else F.pos.push(p);
      syncControls(); update();
    };
    $('ptiles').onclick = function (e) {
      var b = e.target.closest('button'); if (!b) return;
      var p = b.dataset.pos;
      F.pos = (F.pos.length === 1 && F.pos[0] === p) ? [] : [p];
      syncControls(); update();
    };
  }

  function isDefault() {
    var d = C.defaults(DATA);
    return F.from === d.from && F.to === d.to && F.team === 'Todos' && !F.pos.length && !F.q.trim() && F.pend;
  }

  function curPreset() {
    var m = PRE.filter(function (k) { var r = C.preset(DATA, k); return r.from === F.from && r.to === F.to; });
    if (!m.length) return null;
    return activePreset && m.indexOf(activePreset) >= 0 ? activePreset : m[0];
  }
  function rangeText() {
    var a = F.from, b = F.to;
    return a.slice(0, 4) === b.slice(0, 4) ? C.fmtShort(a) + ' – ' + C.fmtFull(b) : C.fmtFull(a) + ' – ' + C.fmtFull(b);
  }

  function syncControls() {
    $('ffrom').value = F.from; $('fto').value = F.to; $('fq').value = F.q; $('fpend').checked = F.pend;
    $('fteam').querySelectorAll('button').forEach(function (b) { b.setAttribute('aria-pressed', b.dataset.team === F.team); });
    var cp = curPreset();
    $('fpre').querySelectorAll('button').forEach(function (b) { b.setAttribute('aria-pressed', b.dataset.preset === cp); });
    $('frtext').textContent = rangeText();
    $('fptext').textContent = 'Posições: ' + (!F.pos.length ? 'todas' : F.pos.length <= 2 ? F.pos.join(', ') : F.pos.length + ' selecionadas');
    $('fpos').innerHTML = C.positionsFor(DATA, F.team).map(function (p) {
      return '<button type="button" data-pos="' + E(p) + '" aria-pressed="' + (F.pos.indexOf(p) >= 0) + '">' + E(p) + '</button>';
    }).join('');
  }

  function summary() { // filtros ativos (sem o período)
    var parts = [];
    if (F.team !== 'Todos') parts.push('Time: ' + F.team);
    if (F.pos.length) parts.push('Posição: ' + F.pos.join(', '));
    if (F.q.trim()) parts.push('Pessoa: “' + F.q.trim() + '”');
    if (!F.pend) parts.push('pendentes (?) não contados');
    return parts;
  }
  function periodActive() { var d = C.defaults(DATA); return F.from !== d.from || F.to !== d.to; }

  /* ---------- barra superior (desktop) ---------- */
  function setupTopbar() {
    var tb = $('topbar'), fl = $('filters'), tick = false;
    function check() {
      tick = false;
      var r = fl.getBoundingClientRect();
      tb.hidden = !(r.bottom < 0);
    }
    window.addEventListener('scroll', function () { if (!tick) { tick = true; requestAnimationFrame(check); } }, { passive: true });
    window.addEventListener('resize', check);
    $('tbfilters').onclick = function () {
      var red = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      fl.scrollIntoView({ behavior: red ? 'auto' : 'smooth', block: 'start' });
      var b = $('fpre').querySelector('button[aria-pressed=true]') || $('fpre').querySelector('button');
      setTimeout(function () { b.focus({ preventScroll: true }); }, red ? 0 : 400);
    };
    check();
  }

  /* ---------- hash ---------- */
  function saveHash() {
    var d = C.defaults(DATA), o = {};
    if (F.from !== d.from) o.from = F.from;
    if (F.to !== d.to) o.to = F.to;
    if (F.team !== 'Todos') o.team = F.team;
    if (F.pos.length) o.pos = F.pos;
    if (F.q.trim()) o.q = F.q.trim();
    if (!F.pend) o.pend = false;
    var h = Object.keys(o).length ? '#' + encodeURIComponent(JSON.stringify(o)) : '';
    if (h !== location.hash) history.replaceState(null, '', location.pathname + location.search + h);
  }
  function applyHash(initial) {
    var raw = location.hash.slice(1);
    var d = C.defaults(DATA);
    if (!initial) F = d;
    if (!raw) return;
    var o;
    try { if (raw.indexOf('f=') === 0) raw = raw.slice(2); o = JSON.parse(decodeURIComponent(raw)); } catch (e) { return; }
    if (!o || typeof o !== 'object' || Array.isArray(o)) return;
    var dates = DATA.sundays.map(function (s) { return s.date; });
    if (typeof o.from === 'string' && dates.indexOf(o.from) >= 0) F.from = o.from;
    if (typeof o.to === 'string' && dates.indexOf(o.to) >= 0) F.to = o.to;
    if (F.from > F.to) { F.from = d.from; F.to = d.to; }
    if (o.team === 'Banda' || o.team === 'Vocal') { if (DATA.team_positions[o.team]) F.team = o.team; }
    if (Array.isArray(o.pos)) F.pos = o.pos.filter(function (p, i, a) { return typeof p === 'string' && C.positionsFor(DATA, F.team).indexOf(p) >= 0 && a.indexOf(p) === i; });
    if (typeof o.q === 'string') F.q = o.q.slice(0, 60);
    if (o.pend === false) F.pend = false;
  }

  /* ---------- helpers de desenho ---------- */
  var lab = function (i) { return i == null ? '-' : M.labels[i]; };
  var plural = function (n, a, b) { return n + ' ' + (n === 1 ? a : b); };
  var posp = function (p) { return '<span class="posp" role="img" aria-label="' + E(p) + '" title="' + E(p) + '"><i style="background:' + pcol(p) + '"></i><span class="bt">' + E(p) + '</span></span>'; };
  var tagb = function (cls, t) { return '<span class="badge ' + cls + ' tag" role="img" aria-label="' + t + '" title="' + t + '"><span class="bt">' + t + '</span></span>'; };

  function table(id, cols, rows, emptyMsg) {
    var box = $(id);
    if (!rows.length) { box.innerHTML = emptyMsg || EMPTY; delete tableDraw[id]; return; }
    function draw() {
      var st = sortState[id], r = rows.slice();
      if (st && cols[st.i]) {
        var c = cols[st.i];
        r.sort(function (a, b) {
          var x = c.v(a), y = c.v(b);
          if (x == null && y == null) return 0; if (x == null) return 1; if (y == null) return -1;
          return (typeof x === 'string' ? nm(x, y) : x - y) * st.dir;
        });
      }
      box.innerHTML = '<div class="tw"><table><thead><tr>' + cols.map(function (c, i) {
        var on = st && st.i === i;
        return '<th scope="col" tabindex="0" class="' + (c.num ? 'num ' : '') + (on ? (st.dir > 0 ? 'asc' : 'desc') : '') + '" data-i="' + i + '" title="' + E(c.t || c.h) + '"' + (c.s ? ' aria-label="' + E(c.t || c.h) + '"' : '') + ' aria-sort="' + (on ? (st.dir > 0 ? 'ascending' : 'descending') : 'none') + '">' +
          (c.s ? '<span class="hf">' + c.h + '</span><span class="hs" aria-hidden="true">' + c.s + '</span>' : c.h) + '</th>';
      }).join('') + '</tr></thead><tbody>' + r.map(function (x) {
        return '<tr>' + cols.map(function (c) { return '<td class="' + (c.num ? 'num' : '') + '">' + (c.f ? c.f(x) : E(c.v(x) == null ? '-' : c.v(x))) + '</td>'; }).join('') + '</tr>';
      }).join('') + '</tbody></table></div>';
    }
    tableDraw[id] = draw; draw();
  }
  function sortTh(th, byKey) {
    var box = th.closest('[id]'); while (box && !tableDraw[box.id]) box = box.parentElement && box.parentElement.closest('[id]');
    if (!box) return;
    var i = +th.dataset.i, st = sortState[box.id];
    if (st && st.i === i) st.dir = -st.dir; else sortState[box.id] = { i: i, dir: th.classList.contains('num') ? -1 : 1 };
    tableDraw[box.id]();
    if (byKey) { var n = box.querySelector('th[data-i="' + i + '"]'); if (n) n.focus(); }
  }
  document.addEventListener('click', function (e) {
    var th = e.target.closest && e.target.closest('th[data-i]'); if (th) sortTh(th, false);
  });
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    var th = e.target.closest && e.target.closest('th[data-i]'); if (!th) return;
    e.preventDefault(); sortTh(th, true);
  });
  document.addEventListener('toggle', function (e) { var d = e.target; if (d.dataset && d.dataset.k) detOpen[d.dataset.k] = d.open; }, true);

  function heat(el, rows, hlName) {
    if (!rows.length) { $(el).innerHTML = EMPTY; return; }
    var L = M.labels;
    $(el).innerHTML = '<table class="hm" style="min-width:' + (190 + L.length * 44) + 'px"><thead><tr><th class="nmh" scope="col">Nome</th>' + L.map(function (l) { return '<th scope="col">' + l + '</th>'; }).join('') + '</tr></thead><tbody>' +
      rows.map(function (r) {
        return '<tr' + (hlName && r.key === hlName ? ' class="hl"' : '') + '><td class="nm' + (r.red ? ' red' : '') + '" title="' + E(r.t || r.n) + '">' + E(r.n) + '</td>' +
          r.cells.map(function (c) { return '<td><div class="c ' + c[0] + '" title="' + E(c[1]) + '">' + c[2] + '</div></td>'; }).join('') + '</tr>';
      }).join('') + '</tbody></table>';
  }

  /* ---------- render ---------- */
  function update(skipHash) {
    M = C.compute(DATA, F);
    var parts = summary(), n = parts.length + (periodActive() ? 1 : 0);
    $('fsummary').textContent = n ? 'Filtros ativos: ' + (periodActive() ? ['Período: ' + rangeText()].concat(parts) : parts).join(' · ') : 'Nenhum filtro ativo (todos os domingos).';
    $('ftlabel').textContent = 'Filtros' + (n ? ' (' + n + ')' : '');
    $('tbsum').textContent = rangeText() + (parts.length ? ' · ' + parts.join(' · ') : '');
    $('fclear').hidden = $('fclear2').hidden = isDefault();
    $('frtext').textContent = rangeText();
    $('fptext').textContent = 'Posições: ' + (!F.pos.length ? 'todas' : F.pos.length <= 2 ? F.pos.join(', ') : F.pos.length + ' selecionadas');
    if (!skipHash) saveHash();
    renderHead(); renderPeople(); renderSongs(); renderTeams(); renderFoot();
    document.querySelectorAll('details[data-k]').forEach(function (d) { if (detOpen[d.dataset.k] != null) d.open = detOpen[d.dataset.k]; });
  }

  function renderHead() {
    var k = M.kpi;
    $('kpis').innerHTML = [['domingos com dados', k.domingos], ['músicas diferentes', k.musicas], ['pessoas escaladas', k.pessoas], ['posições', k.posicoes], ['músicas por domingo', k.mediaMus], ['escalas por domingo', k.mediaPes]]
      .map(function (x) { return '<div class="kpi"><b>' + String(x[1]).replace('.', ',') + '</b><span>' + x[0] + '</span></div>'; }).join('');
  }

  function matchedName() { // exatamente uma pessoa corresponde à busca?
    var q = C.norm(F.q); if (!q) return null;
    var set = {};
    DATA.sundays.forEach(function (s) { s.people.forEach(function (p) { if (C.norm(p.name).indexOf(q) >= 0) set[p.name] = 1; }); });
    var k = Object.keys(set); return k.length === 1 ? k[0] : null;
  }

  function renderPeople() {
    var P = M.pairs, has = P.length > 0;
    var nz = P.filter(function (x) { return x.sundays > 0; });
    var order = DATA.position_order, po = function (p) { return order.indexOf(p); };
    var present = order.filter(function (p) { return M.posTotals[p] > 0; });
    $('plegend').innerHTML = present.map(function (p) { return '<span><s style="background:' + pcol(p) + '"></s>' + E(p) + '</span>'; }).join('');
    var served = {}; M.pplHeat.forEach(function (r) { served[r.name] = r.served; });

    var pers = M.persons.filter(function (r) { return r.total > 0; });
    if (!pers.length) { $('pbars').innerHTML = EMPTY; $('gbars').innerHTML = EMPTY; $('pmore').hidden = true; }
    else {
      var mx = Math.max.apply(null, pers.map(function (r) { return r.total; }));
      var shown = showAllPeople ? pers : pers.slice(0, TOP_PEOPLE);
      $('pbars').innerHTML = shown.map(function (r) {
        var ps = order.filter(function (p) { return r.by[p]; }).sort(function (a, b) { return r.by[b] - r.by[a] || po(a) - po(b); });
        var sv = served[r.name] || 0;
        return '<div class="prow" data-person="' + E(r.name) + '"><div class="pn"><span class="pname" title="' + E(r.name) + '">' + E(r.name) + '</span><span class="psub">' + plural(sv, 'domingo', 'domingos') + ' · ' + ps.map(E).join(', ') + '</span></div>' +
          '<div class="pbar" role="img" aria-label="' + E(r.name + ': ' + ps.map(function (p) { return p + ' ' + r.by[p]; }).join(', ')) + '">' +
          ps.map(function (p) { return '<span title="' + E(p) + ': ' + r.by[p] + '" style="width:' + (r.by[p] / mx * 100) + '%;background:' + pcol(p) + '"></span>'; }).join('') + '</div><div class="pt">' + r.total + '</div></div>';
      }).join('');
      var more = $('pmore');
      more.hidden = curView !== 'pes' || pers.length <= TOP_PEOPLE;
      more.textContent = showAllPeople ? 'Mostrar menos' : 'Ver as ' + pers.length + ' pessoas';
      more.setAttribute('aria-expanded', showAllPeople);
      // agrupado por posição
      var mp = Math.max.apply(null, nz.map(function (x) { return x.sundays; })), h = '';
      order.forEach(function (p) {
        var r = nz.filter(function (x) { return x.pos === p; }).sort(function (a, b) { return b.sundays - a.sundays || nm(a.name, b.name); });
        if (!r.length) return;
        var tp = M.posTotals[p];
        h += '<div class="pgrp"><div class="gh"><i style="background:' + pcol(p) + '"></i><b>' + E(p) + '</b><span>' + plural(tp, 'escala', 'escalas') + ' · ' + plural(r.length, 'pessoa', 'pessoas') + '</span></div><div class="plist">' +
          r.map(function (x) {
            return '<div class="prow g" data-person="' + E(x.name) + '"><div class="pn"><span class="pname" title="' + E(x.name) + '">' + E(x.name) + '</span></div><div class="pbar" role="img" aria-label="' + E(x.name + ' · ' + x.pos + ': ' + x.sundays) + '"><span title="' + E(x.pos) + ': ' + x.sundays + '" style="width:' + (x.sundays / mp * 100) + '%;background:' + pcol(p) + '"></span></div><div class="pt">' + x.sundays + '</div></div>';
          }).join('') + '</div></div>';
      });
      $('gbars').innerHTML = h;
    }
    // tiles de posição
    var tiles = F.pos.length ? M.posOptions : M.posOptions.filter(function (p) { return M.posTotals[p] > 0; });
    $('ptiles').innerHTML = tiles.length ? tiles.map(function (p) {
      var np = nz.filter(function (x) { return x.pos === p; }).length, on = F.pos.indexOf(p) >= 0, tot = M.posTotals[p] || 0;
      return '<button type="button" class="ptile' + (tot ? '' : ' z') + '" data-pos="' + E(p) + '" aria-pressed="' + on + '" style="--pc:' + pcol(p) + '"><span class="ta">' + E(p) + '</span><span class="tb">' + tot + '</span><span class="tc">' + plural(np, 'pessoa', 'pessoas') + '</span></button>';
    }).join('') : EMPTY;
    // mapa
    heat('phm', M.pplHeat.map(function (r) {
      return { key: r.name, n: r.name, t: r.name + ' — ' + plural(r.served, 'domingo', 'domingos'), cells: r.cells.map(function (c) { return [c.kind ? 'c-' + c.kind : '', c.tip, c.g]; }) };
    }), matchedName());
    // sequências
    var PQ = [];
    M.pplHeat.forEach(function (r) { r.streaks.forEach(function (k) { PQ.push({ n: r.name, a: k[0], b: k[1], len: k[2] }); }); });
    PQ.sort(function (a, b) { return b.len - a.len || a.a - b.a || nm(a.n, b.n); });
    table('pqtab', [
      { h: 'Nome', v: function (x) { return x.n; } },
      { h: 'Início', num: 1, v: function (x) { return x.a; }, f: function (x) { return M.labels[x.a]; } },
      { h: 'Fim', num: 1, v: function (x) { return x.b; }, f: function (x) { return M.labels[x.b]; } },
      { h: 'Domingos seguidos', s: 'Seg.', num: 1, v: function (x) { return x.len; }, f: function (x) { return '<span class="badge b-seq">' + x.len + '</span>'; } }
    ], PQ, has ? '<div class="empty">Nenhuma sequência de 2+ domingos nos filtros selecionados.</div>' : EMPTY);
    // tabela
    table('ptab', [
      { h: 'Nome', v: function (x) { return x.name; }, f: function (x) { return E(x.name) + (x.tag === 'top' ? tagb('b-top', 'Mais escalado') : x.tag === 'low' ? tagb('b-low', 'Menos escalado') : ''); } },
      { h: 'Posição', s: 'Pos.', v: function (x) { return x.pos; }, f: function (x) { return posp(x.pos); } },
      { h: 'Domingos', s: 'Dom.', num: 1, v: function (x) { return x.sundays; } },
      { h: 'Pendentes (?)', s: '?', num: 1, v: function (x) { return x.pend; } },
      { h: 'Recusas (N)', s: 'N', num: 1, v: function (x) { return x.neg; } },
      { h: 'Último domingo', s: 'Últ.', num: 1, v: function (x) { return x.last; }, f: function (x) { return lab(x.last); } },
      { h: 'Semanas desde a última escala', s: 'Sem.', num: 1, v: function (x) { return x.weeks; } }
    ], P);
  }

  function setView(v) {
    curView = v;
    $('pbars').hidden = v !== 'pes'; $('gbars').hidden = v !== 'pos';
    $('vpes').setAttribute('aria-pressed', v === 'pes'); $('vpos').setAttribute('aria-pressed', v === 'pos');
    $('vsub').textContent = v === 'pes' ? 'escalas no período, por posição' : 'escalas no período, agrupadas por posição';
    if (M) renderPeople();
  }

  function renderSongs() {
    var S = M.songs.slice().sort(function (a, b) { return b.count - a.count || nm(a.name, b.name); });
    var NMs = function (s) { return s.registered ? E(s.name) : '<span class="red">' + E(s.name) + '</span>'; };
    if (!S.length) {
      ['spd', 'sbars', 'shm'].forEach(function (id) { $(id).innerHTML = EMPTY; });
      $('evl').innerHTML = ''; $('sstat').textContent = ''; $('smore').hidden = true; $('unreg').innerHTML = EMPTY;
      table('stab', [], []); table('qtab', [], []); return;
    }
    // mais tocadas
    var mx = S[0].count, list = showAllSongs ? S : S.slice(0, TOP_SONGS);
    $('sbars').innerHTML = list.map(function (s, i) {
      return '<li><span class="rk">' + (i + 1) + '</span><span class="sn' + (s.registered ? '' : ' red') + '">' + E(s.name) + '</span><span class="sb" role="img" aria-label="' + s.count + '"><i style="width:' + (s.count / mx * 100) + '%"></i></span><span class="sv">' + s.count + '</span></li>';
    }).join('');
    var once = S.filter(function (s) { return s.count === 1; }).length;
    $('sstat').textContent = once + ' das ' + S.length + ' músicas foram tocadas uma única vez.';
    $('smore').hidden = S.length <= TOP_SONGS;
    $('smore').textContent = showAllSongs ? 'Mostrar menos' : 'Ver todas as músicas';
    $('smore').setAttribute('aria-expanded', showAllSongs);
    // não cadastradas
    var U = S.filter(function (s) { return !s.registered; }).map(function (s) { return s.name; }).sort(nm);
    $('unreg').innerHTML = U.length ? U.map(function (u) { return '<span class="chip">' + E(u) + '</span>'; }).join('') : '<div class="empty" style="width:100%">Todas as músicas do período estão cadastradas.</div>';
    // por domingo
    var D = M.days.filter(function (d) { return d.hasSongs; });
    var spm = Math.max.apply(null, D.map(function (d) { return d.songs; }).concat([1])), H = 140;
    $('spd').style.gridTemplateColumns = 'repeat(' + D.length + ',minmax(38px,1fr))';
    $('spd').innerHTML = D.map(function (d) {
      var ev = d.events.length;
      return '<div class="col1' + (ev ? ' ev' : '') + '" title="' + E(d.label + ': ' + plural(d.songs, 'música', 'músicas') + (ev ? ' · ' + d.events.join(', ') : '')) + '"><div class="pl"><span class="cv">' + d.songs + '</span><i class="cb' + (ev ? ' e' : '') + '" data-v="' + d.songs + '" style="height:' + (d.songs / spm * H).toFixed(2) + 'px"></i></div><span class="cd">' + d.label + '</span></div>';
    }).join('');
    var De = D.filter(function (d) { return d.events.length; });
    $('evl').innerHTML = De.map(function (d) { return '<li><strong>' + E(d.label) + '</strong> ' + d.events.map(E).join(' · ') + '</li>'; }).join('');
    // detalhes
    var ms = Math.max.apply(null, S.map(function (s) { return s.maxstreak; }));
    table('stab', [
      { h: 'Música', v: function (x) { return x.name; }, f: function (x) { return NMs(x) + (x.tag === 'top' ? tagb('b-top', 'Mais repetida') : x.tag === 'low' ? tagb('b-low', 'Só 1 vez') : '') + (x.maxstreak >= 2 && x.maxstreak === ms ? tagb('b-seq', 'Maior sequência') : ''); } },
      { h: 'Vezes', num: 1, v: function (x) { return x.count; } },
      { h: 'Primeira', s: '1ª', num: 1, v: function (x) { return x.first; }, f: function (x) { return lab(x.first); } },
      { h: 'Última', s: 'Últ.', num: 1, v: function (x) { return x.last; }, f: function (x) { return lab(x.last); } },
      { h: 'Maior sequência (dom. seguidos)', s: 'Seq.', num: 1, v: function (x) { return x.maxstreak; }, f: function (x) { return x.maxstreak >= 2 ? '<span class="badge b-seq">' + x.maxstreak + '</span>' : x.maxstreak; } },
      { h: 'Menor intervalo (sem.)', s: 'Int.', num: 1, v: function (x) { return x.mingap; }, f: function (x) { return x.mingap == null ? '-' : x.mingap; } }
    ], S);
    var Q = [];
    M.songs.forEach(function (s) { s.streaks.forEach(function (k) { Q.push({ n: s.name, reg: s.registered, a: k[0], b: k[1], len: k[2] }); }); });
    Q.sort(function (a, b) { return b.len - a.len || a.a - b.a; });
    table('qtab', [
      { h: 'Música', v: function (x) { return x.n; }, f: function (x) { return NMs({ name: x.n, registered: x.reg }); } },
      { h: 'Início', num: 1, v: function (x) { return x.a; }, f: function (x) { return M.labels[x.a]; } },
      { h: 'Fim', num: 1, v: function (x) { return x.b; }, f: function (x) { return M.labels[x.b]; } },
      { h: 'Domingos seguidos', s: 'Seg.', num: 1, v: function (x) { return x.len; }, f: function (x) { return '<span class="badge b-seq">' + x.len + '</span>'; } }
    ], Q, '<div class="empty">Nenhuma sequência de 2+ domingos no período.</div>');
    var inSeq = function (s) { var m = {}; s.streaks.forEach(function (k) { for (var i = k[0]; i <= k[1]; i++) m[i] = 1; }); return m; };
    var SH = M.songs.filter(function (s) { return s.streaks.length; }).sort(function (a, b) { return b.maxstreak - a.maxstreak || nm(a.name, b.name); })
      .concat(M.songs.filter(function (s) { return !s.streaks.length; }).sort(function (a, b) { return b.count - a.count || nm(a.name, b.name); }));
    heat('shm', SH.map(function (s) {
      var q = inSeq(s);
      return { key: s.name, n: s.name, red: !s.registered, cells: s.plays.map(function (p, i) { return p ? [q[i] ? 'c-s' : 'c-p', M.labels[i] + ' - tocada' + (q[i] ? ' (sequência)' : ''), ''] : ['', M.labels[i], '']; }) };
    }));
  }

  // domingos (no período) em que cada pessoa tocou num time sem constar como membro
  function playedDates(t) {
    var allowed = C.positionsFor(DATA, F.team), ok = F.pos.filter(function (p) { return allowed.indexOf(p) >= 0; }), res = {};
    DATA.sundays.forEach(function (s) {
      if (s.date < F.from || s.date > F.to) return;
      s.people.forEach(function (a) {
        if (a.team !== t.short || !(a.status === 'S' || (a.status === '?' && F.pend))) return;
        if (ok.length && ok.indexOf(a.position) < 0) return;
        var l = res[a.name] || (res[a.name] = []); if (l.indexOf(s.label) < 0) l.push(s.label);
      });
    });
    return res;
  }

  function renderTeams() {
    var T = M.teams;
    if (!T.length) { $('teams').innerHTML = EMPTY; $('tnotes').innerHTML = ''; return; }
    var filtered = F.q.trim();
    $('teams').innerHTML = T.map(function (t) {
      var ns = t.notScheduled, key = 'dm-' + t.short.replace(/[^A-Za-z0-9]/g, '_'), dates = playedDates(t);
      var notes = t.schedNotMember.filter(function (x) { return (dates[x] || []).length; }).map(function (x) {
        return '<p><strong>' + E(x) + '</strong> tocou em ' + dates[x].map(E).join(', ') + ' sem estar cadastrado no time.</p>';
      }).join('');
      return '<section class="card tcard" aria-labelledby="h-' + key + '"><h2 id="h-' + key + '">' + E(t.short) + '</h2>' +
        '<div class="tnums"><div><b>' + t.total + '</b><span>cadastrados</span></div><div><b>' + t.scheduled + '</b><span>escalados</span></div><div><b class="r">' + (t.total - t.scheduled) + '</b><span>sem escala</span></div></div>' +
        (ns.length ? '<div class="ns"><div class="t">Não escalados no período' + (filtered ? ' (filtrado por pessoa)' : '') + '</div>' + ns.map(function (x) { return '<span class="chip">' + E(x) + '</span>'; }).join('') + '</div>'
          : '<div class="ns okb"><div class="t">' + (filtered ? 'Nenhum dos filtrados' : 'Todos foram escalados') + '</div></div>') +
        (t.posFiltered ? '<p class="note">Por posição: considera quem já tocou essa posição no histórico.</p>' +
          (t.unknownPos.length ? '<p class="note">Sem posição conhecida (não contados): ' + t.unknownPos.map(E).join(', ') + '</p>' : '') : '') +
        notes + '<p class="pp">Posições: ' + t.positions.map(E).join(', ') + (F.pos.length ? ' (filtro de posição ativo)' : '') + '</p>' +
        '<details data-k="' + key + '"><summary>Membros (' + t.members.length + ')</summary><div id="tt-' + key + '"></div></details></section>';
    }).join('');
    T.forEach(function (t) {
      table('tt-dm-' + t.short.replace(/[^A-Za-z0-9]/g, '_'), [
        { h: 'Nome', v: function (x) { return x.name; } },
        t.posFiltered
          ? { h: 'Escalas (posição)', s: 'Esc. pos.', num: 1, v: function (x) { return x.nPos; }, f: function (x) { return x.nPos ? x.nPos : '<span class="badge b-zero">0</span>'; } }
          : { h: 'Escalas', num: 1, v: function (x) { return x.n; }, f: function (x) { return x.n ? x.n : '<span class="badge b-zero">0</span>'; } },
        { h: 'Último', num: 1, v: function (x) { return x.last; }, f: function (x) { return lab(x.last); } }
      ], t.members);
    });
    var tw = DATA.teams_without_members || [];
    $('tnotes').textContent = tw.length ? 'Times sem membros cadastrados no Planning: ' + tw.join(', ') + '.' : '';
  }

  function renderFoot() {
    var last = M.n ? M.labels[M.n - 1] : C.fmtShort(F.to);
    $('foot').innerHTML = '<p>Até ' + E(last) + (M.n ? '/' + (M.days[M.n - 1].date.slice(0, 4)) : '') + '. “?” (pendente) ' + (F.pend ? 'conta como escalado' : 'não conta como escalado (filtro ativo)') + '; recusas (N) não contam. Inclui músicas lançadas como texto. Equipe de Som não incluída.</p>' +
      '<p>Sequência = domingos adjacentes. Posições conforme o Planning (Electric Guitar = Guitarra; Coral reclassificado em Tenor/Soprano/Contralto); demais times não incluídos. Sem dados — músicas: ' + E(M.nodataSongs.join(', ') || 'nenhum') + '; pessoas: ' + E(M.nodataPeople.join(', ') || 'nenhum') + ' (excluídos das médias).</p>';
  }

  /* ---------- abas (ARIA) ---------- */
  function setupTabs() {
    document.querySelectorAll('[role=tablist]').forEach(function (tl) {
      var tabs = Array.prototype.slice.call(tl.querySelectorAll(':scope>[role=tab]'));
      function sel(t, f) {
        tabs.forEach(function (b) { var on = b === t; b.setAttribute('aria-selected', on); b.tabIndex = on ? 0 : -1; $(b.getAttribute('aria-controls')).hidden = !on; });
        if (f) { t.focus(); t.scrollIntoView({ block: 'nearest', inline: 'nearest' }); }
      }
      tabs.forEach(function (t, i) {
        t.onclick = function () { sel(t); };
        t.onkeydown = function (e) {
          var k = e.key, j = null;
          if (k === 'ArrowRight') j = (i + 1) % tabs.length; else if (k === 'ArrowLeft') j = (i - 1 + tabs.length) % tabs.length; else if (k === 'Home') j = 0; else if (k === 'End') j = tabs.length - 1;
          if (j != null) { e.preventDefault(); sel(tabs[j], 1); }
        };
      });
      sel(tabs[0]);
    });
    $('vpes').onclick = function () { setView('pes'); }; $('vpos').onclick = function () { setView('pos'); };
    $('pmore').onclick = function () { showAllPeople = !showAllPeople; renderPeople(); };
    $('smore').onclick = function () { showAllSongs = !showAllSongs; renderSongs(); };
  }

  load();
})();
