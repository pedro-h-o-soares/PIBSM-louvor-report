/* Cálculo puro das métricas do relatório (sem DOM). Usado no navegador (window.Compute)
   e no Node (scripts/compute_cli.js, scripts/check.py). Toda a lógica de filtros vive aqui. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.Compute = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';
  var MES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'];

  function norm(s) {
    return String(s == null ? '' : s).normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();
  }
  function ts(iso) { var p = iso.split('-'); return Date.UTC(+p[0], +p[1] - 1, +p[2]); }
  function weeksBetween(a, b) { return Math.floor((ts(b) - ts(a)) / 86400000 / 7); }
  function fmtShort(iso) { var p = iso.split('-'); return p[2] + '/' + MES[+p[1] - 1]; }
  function fmtFull(iso) { return fmtShort(iso) + '/' + iso.slice(0, 4); }
  function subMonths(iso, n) {
    var y = +iso.slice(0, 4), m = +iso.slice(5, 7) - 1 - n, d = +iso.slice(8, 10);
    y += Math.floor(m / 12); m = ((m % 12) + 12) % 12;
    var dim = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
    return y + '-' + String(m + 1).padStart(2, '0') + '-' + String(Math.min(d, dim)).padStart(2, '0');
  }
  function roundHalfEven(x) { // igual ao round() do Python, para reproduzir o relatório antigo
    var r = Math.round(x);
    return (Math.abs(x % 1) === 0.5 && r % 2 !== 0) ? r - 1 : r;
  }
  function streaksOf(idxs) { // idxs ordenados; sequências de índices adjacentes (2+)
    var out = [], i = 0;
    while (i < idxs.length) {
      var j = i;
      while (j + 1 < idxs.length && idxs[j + 1] === idxs[j] + 1) j++;
      if (j > i) out.push([idxs[i], idxs[j], j - i + 1]);
      i = j + 1;
    }
    return out;
  }

  function defaults(data) {
    return { from: data.sundays[0].date, to: data.sundays[data.sundays.length - 1].date, team: 'Todos', pos: [], q: '', pend: true };
  }

  function preset(data, name) {
    var ds = data.sundays.map(function (s) { return s.date; }), last = ds[ds.length - 1], lo;
    if (name === 'mes') lo = subMonths(last, 1);
    else if (name === '3m') lo = subMonths(last, 3);
    else if (name === 'ano') lo = last.slice(0, 4) + '-01-01';
    else return { from: ds[0], to: last };
    var inc = name === 'ano';
    var from = ds.filter(function (d) { return inc ? d >= lo : d > lo; })[0] || last;
    return { from: from, to: last };
  }

  function positionsFor(data, team) {
    return team && team !== 'Todos' ? (data.team_positions[team] || []) : data.position_order;
  }

  function compute(data, f) {
    f = Object.assign(defaults(data), f || {});
    var S = data.sundays.filter(function (s) { return s.date >= f.from && s.date <= f.to; });
    var n = S.length;
    var labels = S.map(function (s) { return s.label; });
    var lastDate = n ? S[n - 1].date : null;
    var teamOn = f.team !== 'Todos';
    var allowed = positionsFor(data, f.team);
    var posSet = null;
    if (f.pos && f.pos.length) {
      var ok = f.pos.filter(function (p) { return allowed.indexOf(p) >= 0; });
      if (ok.length) posSet = ok;
    }
    var qn = norm(f.q);
    var counted = function (st) { return st === 'S' || (st === '?' && !!f.pend); };
    var passNoQ = function (a) { return (!teamOn || a.team === f.team) && (!posSet || posSet.indexOf(a.position) >= 0); };
    var passQ = function (name) { return !qn || norm(name).indexOf(qn) >= 0; };

    // ---- músicas (só período) ----
    var sMap = {}, sOrder = [];
    S.forEach(function (s, i) {
      s.songs.forEach(function (g) {
        if (!sMap[g.name]) { sMap[g.name] = new Array(n).fill(0); sOrder.push(g.name); }
        sMap[g.name][i] = 1;
      });
    });
    var songs = sOrder.map(function (name) {
      var p = sMap[name], pl = [];
      p.forEach(function (v, i) { if (v) pl.push(i); });
      var st = streaksOf(pl), gaps = [];
      for (var k = 1; k < pl.length; k++) gaps.push(weeksBetween(S[pl[k - 1]].date, S[pl[k]].date));
      return {
        name: name, registered: !!(data.songs[name] && data.songs[name].registered), plays: p, count: pl.length,
        first: pl[0], last: pl[pl.length - 1],
        maxstreak: st.length ? Math.max.apply(null, st.map(function (x) { return x[2]; })) : 1,
        streaks: st, mingap: gaps.length ? Math.min.apply(null, gaps) : null
      };
    });
    var smax = songs.reduce(function (m, s) { return Math.max(m, s.count); }, 0);
    songs.forEach(function (s) { s.tag = s.count === smax ? 'top' : (s.count === 1 ? 'low' : ''); });
    var songsByDay = S.map(function (s) { return s.songs.length; });

    // ---- pessoas ----
    var pairs = {}, heat = {};
    S.forEach(function (s, i) {
      s.people.forEach(function (a) {
        if (!passNoQ(a) || !passQ(a.name)) return;
        var k = a.name + '\u0001' + a.position;
        var p = pairs[k] || (pairs[k] = { name: a.name, pos: a.position, team: a.team, cells: new Array(n).fill('') });
        p.cells[i] = a.status;
        var h = heat[a.name] || (heat[a.name] = { name: a.name, days: S.map(function () { return []; }) });
        h.days[i].push([a.position, a.status]);
      });
    });
    var P = Object.keys(pairs).map(function (k) {
      var x = pairs[k], idx = [], pend = 0, neg = 0;
      x.cells.forEach(function (c, i) {
        if (counted(c)) idx.push(i);
        if (c === '?') pend++;
        if (c === 'N') neg++;
      });
      x.sundays = idx.length; x.pend = pend; x.neg = neg;
      x.last = idx.length ? idx[idx.length - 1] : null;
      x.weeks = idx.length ? weeksBetween(S[x.last].date, lastDate) : null;
      return x;
    });
    var ps = P.map(function (x) { return x.sundays; }).sort(function (a, b) { return a - b; });
    var p75 = ps.length ? ps[Math.min(ps.length - 1, roundHalfEven(0.75 * (ps.length - 1)))] : 0;
    P.forEach(function (x) { x.tag = (x.sundays >= p75 && x.sundays > 1) ? 'top' : (x.sundays === 1 ? 'low' : ''); });
    var order = data.position_order;
    var posTotals = {};
    order.forEach(function (p) { posTotals[p] = 0; });
    var persons = {};
    P.forEach(function (x) {
      posTotals[x.pos] = (posTotals[x.pos] || 0) + x.sundays;
      var r = persons[x.name] || (persons[x.name] = { name: x.name, by: {}, total: 0 });
      r.by[x.pos] = x.sundays; r.total += x.sundays;
    });
    var PERS = Object.keys(persons).map(function (k) { return persons[k]; })
      .sort(function (a, b) { return b.total - a.total || a.name.localeCompare(b.name, 'pt-BR'); });

    var pplHeat = Object.keys(heat).map(function (k) {
      var h = heat[k], sv = [];
      h.days.forEach(function (dl, i) { if (dl.some(function (a) { return counted(a[1]); })) sv.push(i); });
      h.served = sv.length; h.streaks = streaksOf(sv);
      var inSeq = {};
      h.streaks.forEach(function (s) { for (var i = s[0]; i <= s[1]; i++) inSeq[i] = 1; });
      h.cells = h.days.map(function (dl, i) {
        var c = dl.filter(function (a) { return counted(a[1]); });
        var q = dl.some(function (a) { return a[1] === '?'; }), neg = dl.some(function (a) { return a[1] === 'N'; });
        var kind = '', g = '';
        if (c.length) {
          var onlyQ = c.every(function (a) { return a[1] === '?'; });
          kind = inSeq[i] ? 's' : (onlyQ ? 'q' : (c.length >= 2 ? 'SS' : 'S'));
          g = c.length >= 2 ? '2' : (onlyQ ? '?' : '');
        } else if (q) { kind = 'q'; g = '?'; }
        else if (neg) { kind = 'N'; g = 'x'; }
        var tip = labels[i] + ' ' + h.name + ': ' + (dl.length ? dl.map(function (a) { return a[0] + ' (' + a[1] + ')'; }).join(', ') : '-') + (inSeq[i] ? ' - em sequência' : '');
        return { kind: kind, g: g, tip: tip };
      });
      return h;
    }).sort(function (a, b) { return b.served - a.served || a.name.localeCompare(b.name, 'pt-BR'); });

    var pplByDay = S.map(function (s) {
      return s.people.filter(function (a) { return passNoQ(a) && passQ(a.name) && counted(a.status); }).length;
    });

    // ---- times ----
    // Times exibidos: time escolhido; senão, se há filtro de posição, só os times que têm alguma das posições; senão todos.
    var teamShown = function (t) {
      if (teamOn) return t.short === f.team;
      if (posSet) return (data.team_positions[t.short] || []).some(function (p) { return posSet.indexOf(p) >= 0; });
      return true;
    };
    var teams = data.teams.filter(teamShown).map(function (t) {
      // Planning Center não informa a posição de cada membro: sem filtro de posição, a pertença ao time
      // é total. Com filtro (posSet), elegíveis = membros cujas posições conhecidas (histórico completo +
      // member_positions) cruzam posSet; escalados = elegíveis com escala contada em posição selecionada.
      var cnt = {}, cntPos = {}, lst = {};
      S.forEach(function (s, i) {
        s.people.forEach(function (a) {
          if (a.team !== t.short || !counted(a.status)) return;
          cnt[a.name] = (cnt[a.name] || 0) + 1; lst[a.name] = i;
          if (passNoQ(a)) cntPos[a.name] = (cntPos[a.name] || 0) + 1;
        });
      });
      var posFiltered = !!posSet;
      var mp = t.member_positions || {};
      var known = function (m) { return mp[m] || []; };
      var elig = function (m) { return !posFiltered || known(m).some(function (p) { return posSet.indexOf(p) >= 0; }); };
      var all = t.members.filter(elig).map(function (m) { return { name: m, n: cnt[m] || 0, nPos: cntPos[m] || 0, last: lst[m] == null ? null : lst[m] }; });
      var hit = function (m) { return posFiltered ? m.nPos > 0 : m.n > 0; };
      var members = all.filter(function (m) { return passQ(m.name); })
        .sort(function (a, b) {
          return posFiltered
            ? (b.nPos - a.nPos || a.name.localeCompare(b.name, 'pt-BR'))
            : (b.n - a.n || a.name.localeCompare(b.name, 'pt-BR'));
        });
      // Não membros que tocaram: com filtro de posição, só quem tem escala contada em posição selecionada.
      var snm = Object.keys(cnt).filter(function (x) { return t.members.indexOf(x) < 0 && passQ(x) && (!posFiltered || (cntPos[x] || 0) > 0); }).sort(function (a, b) { return a.localeCompare(b, 'pt-BR'); });
      var unknownPos = posFiltered ? t.members.filter(function (m) { return !known(m).length && passQ(m); }).sort(function (a, b) { return a.localeCompare(b, 'pt-BR'); }) : [];
      return {
        short: t.short, positions: (data.team_positions[t.short] || []).slice(),
        total: all.length, scheduled: all.filter(hit).length,
        members: members,
        posFiltered: posFiltered,
        notScheduled: all.filter(function (m) { return passQ(m.name) && !hit(m); }).map(function (m) { return m.name; }).sort(function (a, b) { return a.localeCompare(b, 'pt-BR'); }),
        unknownPos: unknownPos,
        schedNotMember: snm
      };
    });

    var sd = [], pd = [];
    S.forEach(function (s, i) { if (s.songs.length) sd.push(i); if (s.people.length) pd.push(i); });
    var sumS = songsByDay.reduce(function (a, b) { return a + b; }, 0);
    var sumP = pd.reduce(function (a, i) { return a + pplByDay[i]; }, 0);
    var round1 = function (x) { return Math.round(x * 10) / 10; };
    var kpi = {
      domingos: S.filter(function (s) { return s.songs.length || s.people.length; }).length,
      musicas: songs.length,
      pessoas: PERS.filter(function (r) { return r.total > 0; }).length,
      posicoes: Object.keys(posTotals).filter(function (p) { return posTotals[p] > 0; }).length,
      mediaMus: sd.length ? round1(sumS / sd.length) : 0,
      mediaPes: pd.length ? round1(sumP / pd.length) : 0
    };
    var days = S.map(function (s, i) {
      return { date: s.date, label: s.label, title: s.title, events: s.events || [], songs: songsByDay[i], hasSongs: songsByDay[i] > 0 };
    });
    return {
      filters: f, labels: labels, n: n, days: days, kpi: kpi,
      nodataSongs: labels.filter(function (_, i) { return !S[i].songs.length; }),
      nodataPeople: labels.filter(function (_, i) { return !S[i].people.length; }),
      songs: songs, songsByDay: songsByDay, pairs: P, p75: p75, posTotals: posTotals, persons: PERS,
      pplHeat: pplHeat, pplByDay: pplByDay, teams: teams, posOptions: allowed, posSelected: posSet || []
    };
  }

  return { compute: compute, defaults: defaults, preset: preset, norm: norm, fmtShort: fmtShort, fmtFull: fmtFull, positionsFor: positionsFor, MES: MES };
});
