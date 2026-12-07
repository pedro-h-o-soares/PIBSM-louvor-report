/* Renderização do relatório. Toda a matemática está em compute.js. */
(function () {
  'use strict';
  var C = window.Compute;
  var $ = function (id) { return document.getElementById(id); };
  var E = function (s) { return String(s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); };
  var nm = function (a, b) { return a.localeCompare(b, 'pt-BR'); };
  var EMPTY = '<div class="empty">Sem dados para os filtros selecionados.</div>';
  var PC = ['#2f6fed', '#e8863a', '#1a9e75', '#c2410c', '#7a4de0', '#0e7490', '#b8860b', '#d6336c', '#4d7c0f', '#111827', '#64748b', '#a16207'];
  var DATA, F, M, pcol = {}, sortState = {}, tableDraw = {};
  var curView = 'pes';

  /* ---------- carga ---------- */
  function load() {
    $('status').className = 'status';
    $('status').textContent = 'Carregando dados…';
    fetch('data.json', { cache: 'no-cache' })
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (d) {
        if (!d || !Array.isArray(d.sundays) || !d.sundays.length) throw new Error('data.json inválido');
        DATA = d; start();
      })
      .catch(function () {
        var s = $('status'); s.className = 'status error';
        s.innerHTML = 'Não foi possível carregar os dados. <button type="button" id="retry">Tentar novamente</button>';
        $('retry').onclick = load;
      });
  }

  function start() {
    DATA.position_order.forEach(function (p, i) { pcol[p] = PC[i % PC.length]; });
    F = C.defaults(DATA);
    buildFilters();
    setupTabs();
    setView('pes');
    applyHash(true);
    syncControls();
    $('status').hidden = true; $('app').hidden = false;
    update(true);
    window.addEventListener('hashchange', function () { applyHash(false); syncControls(); update(true); });
  }

  /* ---------- filtros ---------- */
  function buildFilters() {
    var opts = DATA.sundays.map(function (s) { return '<option value="' + s.date + '">' + C.fmtFull(s.date) + '</option>'; }).join('');
    $('ffrom').innerHTML = opts; $('fto').innerHTML = opts;
    $('ffrom').onchange = function () { F.from = this.value; if (F.to < F.from) F.to = F.from; syncControls(); update(); };
    $('fto').onchange = function () { F.to = this.value; if (F.from > F.to) F.from = F.to; syncControls(); update(); };
    $('fpre').querySelectorAll('button').forEach(function (b) {
      b.onclick = function () { var r = C.preset(DATA, b.dataset.preset); F.from = r.from; F.to = r.to; syncControls(); update(); };
    });
    $('fteam').querySelectorAll('button').forEach(function (b) {
      b.onclick = function () { F.team = b.dataset.team; F.pos = F.pos.filter(function (p) { return C.positionsFor(DATA, F.team).indexOf(p) >= 0; }); syncControls(); update(); };
    });
    var t; $('fq').oninput = function () { var v = this.value; clearTimeout(t); t = setTimeout(function () { F.q = v; update(); }, 120); };
    $('fpend').onchange = function () { F.pend = this.checked; update(); };
    $('fclear').onclick = function () { F = C.defaults(DATA); syncControls(); update(); };
    $('ftoggle').onclick = function () {
      var open = !$('filters').classList.contains('open');
      $('filters').classList.toggle('open', open); this.setAttribute('aria-expanded', open);
    };
    $('fpos').onclick = function (e) {
      var b = e.target.closest('button'); if (!b) return;
      var p = b.dataset.pos, i = F.pos.indexOf(p);
      if (i >= 0) F.pos.splice(i, 1); else F.pos.push(p);
      syncControls(); update();
    };
  }

  function isDefault() {
    var d = C.defaults(DATA);
    return F.from === d.from && F.to === d.to && F.team === 'Todos' && !F.pos.length && !F.q.trim() && F.pend;
  }

  function syncControls() {
    $('ffrom').value = F.from; $('fto').value = F.to; $('fq').value = F.q; $('fpend').checked = F.pend;
    $('fteam').querySelectorAll('button').forEach(function (b) { b.setAttribute('aria-pressed', b.dataset.team === F.team); });
    $('fpre').querySelectorAll('button').forEach(function (b) {
      var r = C.preset(DATA, b.dataset.preset); b.setAttribute('aria-pressed', r.from === F.from && r.to === F.to);
    });
    $('fpos').innerHTML = C.positionsFor(DATA, F.team).map(function (p) {
      return '<button type="button" data-pos="' + E(p) + '" aria-pressed="' + (F.pos.indexOf(p) >= 0) + '">' + E(p) + '</button>';
    }).join('');
  }

  function summary() {
    var d = C.defaults(DATA), parts = [];
    if (F.from !== d.from || F.to !== d.to) parts.push('Período: ' + C.fmtFull(F.from) + ' a ' + C.fmtFull(F.to));
    if (F.team !== 'Todos') parts.push('Time: ' + F.team);
    if (F.pos.length) parts.push('Posição: ' + F.pos.join(', '));
    if (F.q.trim()) parts.push('Pessoa: “' + F.q.trim() + '”');
    if (!F.pend) parts.push('pendentes (?) não contados');
    return parts;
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
  function bars(el, items, max) {
    var col = { top: 'var(--top)', low: 'var(--low)', '': 'var(--base)' };
    $(el).innerHTML = items.map(function (i) {
      return '<div class="bar" title="' + E(i.n) + ': ' + i.v + '"><span class="n' + (i.red ? ' red' : '') + '">' + E(i.n) + '</span><span class="t"><i style="width:' + (i.v / max * 100) + '%;background:' + (i.red ? 'var(--red)' : col[i.tag]) + '"></i></span><span class="v">' + i.v + '</span></div>';
    }).join('');
  }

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
        return '<th class="' + (c.num ? 'num ' : '') + (st && st.i === i ? (st.dir > 0 ? 'asc' : 'desc') : '') + '" data-i="' + i + '" aria-sort="' + (st && st.i === i ? (st.dir > 0 ? 'ascending' : 'descending') : 'none') + '">' + c.h + '</th>';
      }).join('') + '</tr></thead><tbody>' + r.map(function (x) {
        return '<tr>' + cols.map(function (c) { return '<td class="' + (c.num ? 'num' : '') + '">' + (c.f ? c.f(x) : E(c.v(x) == null ? '-' : c.v(x))) + '</td>'; }).join('') + '</tr>';
      }).join('') + '</tbody></table></div>';
    }
    tableDraw[id] = draw; draw();
  }
  document.addEventListener('click', function (e) {
    var th = e.target.closest && e.target.closest('th[data-i]');
    if (!th) return;
    var box = th.closest('[id]'); while (box && !tableDraw[box.id]) box = box.parentElement && box.parentElement.closest('[id]');
    if (!box) return;
    var i = +th.dataset.i, st = sortState[box.id];
    if (st && st.i === i) st.dir = -st.dir; else sortState[box.id] = { i: i, dir: th.classList.contains('num') ? -1 : 1 };
    tableDraw[box.id]();
  });

  function heat(el, rows, hlName) {
    if (!rows.length) { $(el).innerHTML = EMPTY; return; }
    var L = M.labels;
    $(el).innerHTML = '<table><thead><tr><th>Nome</th>' + L.map(function (l) { return '<th>' + l.replace('/', '<br>') + '</th>'; }).join('') + '</tr></thead><tbody>' +
      rows.map(function (r) {
        return '<tr' + (hlName && r.key === hlName ? ' class="hl"' : '') + '><td class="nm' + (r.red ? ' red' : '') + '" title="' + E(r.n) + '">' + E(r.n) + '</td>' +
          r.cells.map(function (c) { return '<td><div class="c ' + c[0] + '" title="' + E(c[1]) + '">' + c[2] + '</div></td>'; }).join('') + '</tr>';
      }).join('') + '</tbody></table>';
  }

  var lab = function (i) { return i == null ? '-' : M.labels[i]; };
  var legendPos = function () { return DATA.position_order.map(function (p) { return '<span><s style="background:' + pcol[p] + '"></s>' + E(p) + '</span>'; }).join(''); };

  /* ---------- render ---------- */
  function update(skipHash) {
    M = C.compute(DATA, F);
    var parts = summary();
    $('fsummary').textContent = parts.length ? 'Filtros ativos: ' + parts.join(' · ') : 'Nenhum filtro ativo (todos os domingos).';
    $('fcount').hidden = !parts.length; $('fcount').textContent = parts.length;
    $('fclear').disabled = isDefault();
    if (!skipHash) saveHash();
    renderHead(); renderPeople(); renderSongs(); renderTeams(); renderFoot();
  }

  function renderHead() {
    var a = M.n ? M.days[0].date : F.from, b = M.n ? M.days[M.n - 1].date : F.to;
    var ya = a.slice(0, 4), yb = b.slice(0, 4);
    $('range').textContent = (ya === yb ? C.fmtShort(a) + ' a ' + C.fmtShort(b) + ' de ' + yb : C.fmtFull(a) + ' a ' + C.fmtFull(b)) + ' · fonte: Planning Center';
    var k = M.kpi;
    $('kpis').innerHTML = [['Domingos com dados', k.domingos], ['Músicas distintas', k.musicas], ['Pessoas', k.pessoas], ['Posições', k.posicoes], ['Músicas por domingo (média)', k.mediaMus], ['Pessoas por domingo (média)', k.mediaPes]]
      .map(function (x) { return '<div class="card kpi"><b>' + String(x[1]).replace('.', ',') + '</b><span>' + x[0] + '</span></div>'; }).join('');
    $('nodata').textContent = 'Sem dados - músicas: ' + (M.nodataSongs.join(', ') || 'nenhum') + '; pessoas: ' + (M.nodataPeople.join(', ') || 'nenhum') + '. Excluídos das médias.';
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
    $('plegend').innerHTML = legendPos(); $('slegend').innerHTML = legendPos();
    // por pessoa
    if (!nz.length) { $('pbars').innerHTML = EMPTY; $('gbars').innerHTML = EMPTY; }
    else {
      var mx = Math.max.apply(null, nz.map(function (x) { return x.sundays; })), g = {}, po = function (p) { return DATA.position_order.indexOf(p); };
      nz.forEach(function (x) { (g[x.name] = g[x.name] || []).push(x); });
      var gs = Object.keys(g).map(function (n) { return { n: n, r: g[n].slice().sort(function (a, b) { return b.sundays - a.sundays || po(a.pos) - po(b.pos); }), t: g[n].reduce(function (a, x) { return a + x.sundays; }, 0) }; })
        .sort(function (a, b) { return b.t - a.t || nm(a.n, b.n); });
      $('pbars').innerHTML = gs.map(function (o) {
        return '<div class="pg" data-person="' + E(o.n) + '"><div class="ph"><b>' + E(o.n) + '</b><span>' + o.r.length + ' posiç' + (o.r.length == 1 ? 'ão' : 'ões') + ' · ' + o.t + ' escala' + (o.t == 1 ? '' : 's') + '</span></div>' +
          o.r.map(function (x) { return '<div class="bar" title="' + E(x.name + ' · ' + x.pos) + ': ' + x.sundays + '"><span class="n"><span class="pill">' + E(x.pos) + '</span></span><span class="t"><i style="width:' + (x.sundays / mx * 100) + '%;background:' + pcol[x.pos] + '"></i></span><span class="v">' + x.sundays + '</span></div>'; }).join('') + '</div>';
      }).join('');
      var h = '';
      DATA.position_order.forEach(function (p) {
        var r = nz.filter(function (x) { return x.pos === p; }).sort(function (a, b) { return b.sundays - a.sundays || nm(a.name, b.name); });
        if (!r.length) return;
        var tp = M.posTotals[p];
        h += '<div class="gh"><s style="background:' + pcol[p] + '"></s>' + E(p) + ' <span>' + tp + ' escala' + (tp == 1 ? '' : 's') + ' · ' + r.length + ' pessoa' + (r.length == 1 ? '' : 's') + '</span></div>' +
          r.map(function (x) { return '<div class="bar" title="' + E(x.name + ' · ' + x.pos) + ': ' + x.sundays + '"><span class="n">' + E(x.name) + '</span><span class="t"><i style="width:' + (x.sundays / mx * 100) + '%;background:' + pcol[p] + '"></i></span><span class="v">' + x.sundays + '</span></div>'; }).join('');
      });
      $('gbars').innerHTML = h;
    }
    // total por pessoa
    var pers = M.persons.filter(function (r) { return r.total > 0; });
    if (!pers.length) $('stk').innerHTML = EMPTY;
    else {
      var m2 = Math.max.apply(null, pers.map(function (r) { return r.total; }));
      $('stk').innerHTML = pers.map(function (r) {
        var ps = DATA.position_order.filter(function (p) { return r.by[p]; });
        return '<div class="bar" title="' + E(r.name) + ': ' + r.total + ' (' + E(ps.map(function (p) { return p + ' ' + r.by[p]; }).join(', ')) + ')"><span class="n">' + E(r.name) + '</span><span class="t stk">' +
          ps.map(function (p) { return '<i title="' + E(p) + ': ' + r.by[p] + '" style="width:' + (r.by[p] / m2 * 100) + '%;background:' + pcol[p] + '"></i>'; }).join('') + '</span><span class="v">' + r.total + '</span></div>';
      }).join('');
    }
    // mapa
    var hl = matchedName();
    heat('phm', M.pplHeat.map(function (r) {
      return { key: r.name, n: r.name + ' (' + r.served + ')', cells: r.cells.map(function (c) { return [c.kind ? 'c-' + c.kind : '', c.tip, c.g]; }) };
    }), hl);
    // sequências
    var PQ = [];
    M.pplHeat.forEach(function (r) { r.streaks.forEach(function (k) { PQ.push({ n: r.name, a: k[0], b: k[1], len: k[2] }); }); });
    PQ.sort(function (a, b) { return b.len - a.len || a.a - b.a || nm(a.n, b.n); });
    table('pqtab', [
      { h: 'Nome', v: function (x) { return x.n; } },
      { h: 'Início', num: 1, v: function (x) { return x.a; }, f: function (x) { return M.labels[x.a]; } },
      { h: 'Fim', num: 1, v: function (x) { return x.b; }, f: function (x) { return M.labels[x.b]; } },
      { h: 'Domingos seguidos', num: 1, v: function (x) { return x.len; }, f: function (x) { return '<span class="badge b-seq">' + x.len + '</span>'; } }
    ], PQ, has ? '<div class="empty">Nenhuma sequência de 2+ domingos nos filtros selecionados.</div>' : EMPTY);
    // tabela
    table('ptab', [
      { h: 'Nome', v: function (x) { return x.name; }, f: function (x) { return E(x.name) + (x.tag === 'top' ? ' <span class="badge b-top">Mais escalado</span>' : x.tag === 'low' ? ' <span class="badge b-low">Menos escalado</span>' : ''); } },
      { h: 'Posição', v: function (x) { return x.pos; }, f: function (x) { return '<span class="pill" style="margin:0">' + E(x.pos) + '</span>'; } },
      { h: 'Domingos', num: 1, v: function (x) { return x.sundays; } },
      { h: 'Pendentes (?)', num: 1, v: function (x) { return x.pend; } },
      { h: 'Recusas (N)', num: 1, v: function (x) { return x.neg; } },
      { h: 'Último domingo', num: 1, v: function (x) { return x.last; }, f: function (x) { return lab(x.last); } },
      { h: 'Semanas desde a última escala', num: 1, v: function (x) { return x.weeks; } }
    ], P);
  }

  function setView(v) {
    curView = v;
    $('pbars').hidden = v !== 'pes'; $('gbars').hidden = v !== 'pos';
    $('vpes').setAttribute('aria-pressed', v === 'pes'); $('vpos').setAttribute('aria-pressed', v === 'pos');
    $('vnote').textContent = v === 'pes' ? 'Cada grupo mostra a pessoa, o número de posições e o total de escalas; uma barra por posição.' : 'Cada grupo mostra a posição, o total de escalas e uma barra por pessoa que serviu nela.';
  }

  function renderSongs() {
    var S = M.songs.slice().sort(function (a, b) { return b.count - a.count || nm(a.name, b.name); });
    var NMs = function (s) { return s.registered ? E(s.name) : '<span class="red">' + E(s.name) + '</span>'; };
    if (!S.length) {
      ['sbars', 'spd', 'shm'].forEach(function (id) { $(id).innerHTML = EMPTY; }); $('evl').innerHTML = '';
      table('stab', [], []); table('qtab', [], []); return;
    }
    var mx = S[0].count;
    bars('sbars', S.map(function (s) { return { n: s.name, v: s.count, tag: s.tag, red: !s.registered }; }), mx);
    var D = M.days.filter(function (d) { return d.hasSongs; });
    var spm = Math.max.apply(null, D.map(function (d) { return d.songs; }).concat([1]));
    $('spd').innerHTML = D.map(function (d) {
      var ev = d.events.length ? d.events : null;
      return '<div class="' + (ev ? 'hasev' : '') + '" title="' + E(d.label + ': ' + d.songs + (ev ? ' | Eventos: ' + ev.join(', ') : '')) + '"><em class="ev">' + (ev ? '★' : '') + '</em><b>' + d.songs + '</b><span class="pl"><i class="' + (ev ? 'e' : '') + '" style="height:' + (d.songs / spm * 100) + '%"></i></span><small>' + d.label.replace('/', '/<br>') + '</small></div>';
    }).join('');
    var De = D.filter(function (d) { return d.events.length; });
    $('evl').innerHTML = De.length ? '<b>★ Eventos especiais</b>' + De.map(function (d) { return '<div>' + E(d.label) + ' — ' + d.events.map(E).join(', ') + '</div>'; }).join('') : '';
    var ms = Math.max.apply(null, S.map(function (s) { return s.maxstreak; }));
    table('stab', [
      { h: 'Música', v: function (x) { return x.name; }, f: function (x) { return NMs(x) + (x.tag === 'top' ? ' <span class="badge b-top">Mais repetida</span>' : x.tag === 'low' ? ' <span class="badge b-low">Só 1 vez</span>' : '') + (x.maxstreak >= 2 && x.maxstreak === ms ? ' <span class="badge b-seq">Maior sequência</span>' : ''); } },
      { h: 'Vezes', num: 1, v: function (x) { return x.count; } },
      { h: 'Primeira', num: 1, v: function (x) { return x.first; }, f: function (x) { return lab(x.first); } },
      { h: 'Última', num: 1, v: function (x) { return x.last; }, f: function (x) { return lab(x.last); } },
      { h: 'Maior sequência (dom. seguidos)', num: 1, v: function (x) { return x.maxstreak; }, f: function (x) { return x.maxstreak >= 2 ? '<span class="badge b-seq">' + x.maxstreak + '</span>' : x.maxstreak; } },
      { h: 'Menor intervalo (sem.)', num: 1, v: function (x) { return x.mingap; }, f: function (x) { return x.mingap == null ? '-' : x.mingap; } }
    ], S);
    var Q = [];
    M.songs.forEach(function (s) { s.streaks.forEach(function (k) { Q.push({ n: s.name, reg: s.registered, a: k[0], b: k[1], len: k[2] }); }); });
    Q.sort(function (a, b) { return b.len - a.len || a.a - b.a; });
    table('qtab', [
      { h: 'Música', v: function (x) { return x.n; }, f: function (x) { return NMs({ name: x.n, registered: x.reg }); } },
      { h: 'Início', num: 1, v: function (x) { return x.a; }, f: function (x) { return M.labels[x.a]; } },
      { h: 'Fim', num: 1, v: function (x) { return x.b; }, f: function (x) { return M.labels[x.b]; } },
      { h: 'Domingos seguidos', num: 1, v: function (x) { return x.len; }, f: function (x) { return '<span class="badge b-seq">' + x.len + '</span>'; } }
    ], Q, '<div class="empty">Nenhuma sequência de 2+ domingos no período.</div>');
    var inSeq = function (s) { var m = {}; s.streaks.forEach(function (k) { for (var i = k[0]; i <= k[1]; i++) m[i] = 1; }); return m; };
    var SH = M.songs.filter(function (s) { return s.streaks.length; }).sort(function (a, b) { return b.maxstreak - a.maxstreak || nm(a.name, b.name); })
      .concat(M.songs.filter(function (s) { return !s.streaks.length; }).sort(function (a, b) { return b.count - a.count || nm(a.name, b.name); }));
    heat('shm', SH.map(function (s) {
      var q = inSeq(s);
      return { key: s.name, n: s.name, red: !s.registered, cells: s.plays.map(function (p, i) { return p ? [q[i] ? 'c-s' : 'c-p', M.labels[i] + ' - tocada' + (q[i] ? ' (sequência)' : ''), ''] : ['', M.labels[i], '']; }) };
    }));
  }

  function renderTeams() {
    var T = M.teams;
    if (!T.length) { $('teams').innerHTML = EMPTY; $('tnotes').innerHTML = ''; return; }
    var lastLab = M.n ? M.labels[M.n - 1] : '';
    var suffix = (F.pos.length ? ' nas posições selecionadas' : '');
    $('teams').innerHTML = T.map(function (t) {
      var ns = t.notScheduled, filtered = F.q.trim() ? ' <span class="pill">filtrado por pessoa</span>' : '';
      return '<div class="card" style="margin-top:12px"><h3>' + E(t.short) + ' — ' + t.total + ' cadastrados · ' + t.scheduled + ' escalados · ' + (t.total - t.scheduled) + ' não escalados</h3><div class="note">Posições: ' + t.positions.map(E).join(', ') + '</div>' +
        '<div class="ns"><b>Não escalados no período (até ' + E(lastLab) + ')' + suffix + filtered + '</b>' + (ns.length ? '<div class="chips">' + ns.map(function (x) { return '<span class="chip red">' + E(x) + '</span>'; }).join('') + '</div>' : '<span class="ok">' + (F.q.trim() ? 'Nenhum dos filtrados' : 'Todos foram escalados') + '</span>') + '</div>' +
        '<div id="tt-' + E(t.short) + '"></div></div>';
    }).join('');
    T.forEach(function (t) {
      table('tt-' + t.short, [
        { h: 'Nome', v: function (x) { return x.name; } },
        { h: 'Escalas no time', num: 1, v: function (x) { return x.n; }, f: function (x) { return x.n ? x.n : '<span class="badge" style="background:var(--red)">0</span>'; } },
        { h: 'Último domingo', num: 1, v: function (x) { return x.last; }, f: function (x) { return lab(x.last); } }
      ], t.members);
    });
    var snm = [];
    T.forEach(function (t) { t.schedNotMember.forEach(function (x) { snm.push(x + ' (' + t.short + ')'); }); });
    var tw = DATA.teams_without_members || [];
    $('tnotes').innerHTML = (snm.length ? '<div>Escalados sem cadastro no time: ' + snm.map(E).join(', ') + '</div>' : '') + (tw.length ? '<div>Times sem membros cadastrados no Planning: ' + tw.map(E).join(', ') + '</div>' : '');
  }

  function renderFoot() {
    var g = DATA.generated_at ? DATA.generated_at.split('-').reverse().join('/') : '-';
    var last = M.n ? M.labels[M.n - 1] : C.fmtShort(F.to);
    $('foot').textContent = 'Atualizado em ' + g + ' · fonte: Planning Center. Até ' + last + '; \'?\' (pendente) ' + (F.pend ? 'contado como escalado' : 'não contado como escalado (filtro ativo)') +
      '; \'N\' (recusa) não conta como escalado; inclui músicas lançadas como texto; sequência = domingos adjacentes. Posições conforme o Planning (Electric Guitar = Guitarra; Coral reclassificado em Tenor/Soprano/Contralto); equipe de Som e demais times não incluídos.';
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
  }

  load();
})();
