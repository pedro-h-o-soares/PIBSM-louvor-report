#!/usr/bin/env python3
"""Verificações de consistência e regressão.  Uso: python3 -I scripts/check.py

(a) esquema de site/data.json
(b) métricas recalculadas em Python x site/compute.js (Node) para vários filtros
(c) regressão x relatório antigo (arquivos de oráculo, se existirem)
Sai com 1 se houver qualquer divergência.
"""
import collections
import datetime
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "site" / "data.json"
ORACLE = Path("/home/claude")  # data_songs.json, data_people.json, data_positions.json, data_events.json, data_teams.json
mm = []


def bad(*a):
    mm.append(a)


# ---------------------------------------------------------------- (a) esquema
data = json.loads(DATA.read_text(encoding="utf-8"))
for k in ("generated_at", "period", "sundays", "songs", "teams", "excluded_teams_people", "teams_without_members",
          "position_order", "team_positions", "review", "warnings"):
    if k not in data:
        bad("schema", "chave ausente", k)
SUN = data["sundays"]
if [s["date"] for s in SUN] != sorted({s["date"] for s in SUN}):
    bad("schema", "domingos fora de ordem")
if data["period"] != {"first": SUN[0]["date"], "last": SUN[-1]["date"]}:
    bad("schema", "period")
TEAMS = {t["short"] for t in data["teams"]}
for s in SUN:
    for k in ("date", "label", "title", "songs", "people", "events"):
        if k not in s:
            bad("schema", s.get("date"), k)
    for g in s["songs"]:
        if g["name"] not in data["songs"] or not isinstance(g["linked"], bool):
            bad("schema", "song", s["date"], g)
    for p in s["people"]:
        if p["status"] not in "S?N" or p["team"] not in TEAMS or p["position"] not in data["position_order"]:
            bad("schema", "person", s["date"], p)
for n, v in data["songs"].items():
    linked_any = any(g["linked"] for s in SUN for g in s["songs"] if g["name"] == n)
    if v["registered"] != (linked_any or n in json.loads((ROOT / "raw/config.json").read_text())["registered_songs_extra"]):
        bad("schema", "registered inconsistente", n)
if data["review"]:
    bad("review", "itens não classificados pendentes", data["review"])

# ---------------------------------------------------------------- (b) Python x Node
def sweeks(a, b):
    return (datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days // 7


def streaks(idx):
    out, i = [], 0
    while i < len(idx):
        j = i
        while j + 1 < len(idx) and idx[j + 1] == idx[j] + 1:
            j += 1
        if j > i:
            out.append([idx[i], idx[j], j - i + 1])
        i = j + 1
    return out


def norm(s):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").lower().strip()


CFG = json.loads((ROOT / "raw/config.json").read_text(encoding="utf-8"))
_fix = lambda n: CFG["name_fixes"].get(" ".join(n.split()), " ".join(n.split()))


def known_positions(t):
    """Posições conhecidas por membro, recalculadas do histórico completo + member_positions."""
    kn = {m: set() for m in t["members"]}
    for s in SUN:
        for a in s["people"]:
            if a["team"] == t["short"] and a["status"] != "N" and a["name"] in kn:
                kn[a["name"]].add(a["position"])
    for nm, ps in CFG.get("member_positions", {}).items():
        if _fix(nm) in kn:
            kn[_fix(nm)] |= set(ps)
    return {m: sorted(v, key=data["position_order"].index) for m, v in kn.items()}


for _t in data["teams"]:
    if _t.get("member_positions") != known_positions(_t):
        bad("schema", "member_positions divergente de recálculo", _t["short"])


def py_metrics(f):
    S = [s for s in SUN if f["from"] <= s["date"] <= f["to"]]
    n = len(S)
    team = f.get("team", "Todos")
    allowed = data["team_positions"][team] if team != "Todos" else data["position_order"]
    pos = [p for p in f.get("pos", []) if p in allowed] or None
    q = norm(f.get("q", ""))
    pend = f.get("pend", True)
    cnt = lambda st: st == "S" or (st == "?" and pend)
    okp = lambda a: (team == "Todos" or a["team"] == team) and (pos is None or a["position"] in pos)
    okq = lambda nm: q in norm(nm)
    out = {}
    names = []
    for s in S:
        for g in s["songs"]:
            if g["name"] not in names:
                names.append(g["name"])
    sg = {}
    for nm in names:
        pl = [i for i, s in enumerate(S) if any(g["name"] == nm for g in s["songs"])]
        gaps = [sweeks(S[a]["date"], S[b]["date"]) for a, b in zip(pl, pl[1:])]
        st = streaks(pl)
        sg[nm] = [len(pl), pl[0], pl[-1], max([x[2] for x in st], default=1), st, max(gaps) if gaps else None]
    out["songs"] = sg
    pairs = {}
    for i, s in enumerate(S):
        for a in s["people"]:
            if okp(a) and okq(a["name"]):
                pairs.setdefault((a["name"], a["position"]), [""] * n)[i] = a["status"]
    pr, ps = {}, []
    for k, cells in pairs.items():
        idx = [i for i, c in enumerate(cells) if cnt(c)]
        pr[k] = [len(idx), cells.count("?"), cells.count("N"), idx[-1] if idx else None,
                 sweeks(S[idx[-1]]["date"], S[-1]["date"]) if idx else None]
        ps.append(len(idx))
    ps.sort()
    p75 = ps[min(len(ps) - 1, int(round(0.75 * (len(ps) - 1))))] if ps else 0
    for k, v in pr.items():
        v.append("top" if v[0] >= p75 and v[0] > 1 else ("low" if v[0] == 1 else ""))
    out["pairs"] = {"|".join(k): v for k, v in pr.items()}
    tot = collections.Counter()
    per = collections.Counter()
    for (nm, p), v in pr.items():
        tot[p] += v[0]
        per[nm] += v[0]
    out["posTotals"] = {p: tot.get(p, 0) for p in data["position_order"]}
    out["persons"] = dict(per)
    heat = {}
    for nm in {k[0] for k in pairs}:
        sv = [i for i, s in enumerate(S) if any(a["name"] == nm and okp(a) and cnt(a["status"]) for a in s["people"])]
        heat[nm] = [len(sv), streaks(sv)]
    out["heat"] = heat
    tms = {}
    for t in data["teams"]:
        # mesma regra de compute.js: time escolhido; senão, com filtro de posição, só times que têm alguma delas; senão todos
        if team != "Todos":
            if t["short"] != team:
                continue
        elif pos is not None:
            if not any(p in pos for p in data["team_positions"].get(t["short"], [])):
                continue
        # Planning não informa a posição de cada membro. Posições conhecidas = histórico completo
        # (qualquer domingo, status != N, neste time) + config member_positions.
        c, cp, last = collections.Counter(), collections.Counter(), {}
        for i, s in enumerate(S):
            for a in s["people"]:
                if a["team"] == t["short"] and cnt(a["status"]):
                    c[a["name"]] += 1
                    last[a["name"]] = i
                    if okp(a):
                        cp[a["name"]] += 1
        kn = known_positions(t)
        elig = [m for m in t["members"] if pos is None or set(kn[m]) & set(pos)]
        hit = (lambda m: cp[m] > 0) if pos is not None else (lambda m: c[m] > 0)
        mem = [m for m in elig if okq(m)]
        tms[t["short"]] = {
            "ns": sorted(m for m in mem if not hit(m)),
            "snm": sorted(x for x in c if x not in t["members"] and okq(x) and (pos is None or cp[x] > 0)),
            "cnt": {m: [c[m], last.get(m), cp[m]] for m in mem},
            "sched": sum(1 for m in elig if hit(m)), "total": len(elig),
            "unk": sorted(m for m in t["members"] if pos is not None and not kn[m] and okq(m)),
        }
    out["teams"] = tms
    sd = [i for i, s in enumerate(S) if s["songs"]]
    pdx = [i for i, s in enumerate(S) if s["people"]]
    sbd = [len(s["songs"]) for s in S]
    pbd = [sum(1 for a in s["people"] if okp(a) and okq(a["name"]) and cnt(a["status"])) for s in S]
    r1 = lambda x: int(x * 10 + 0.5) / 10
    out["kpi"] = {
        "domingos": sum(1 for s in S if s["songs"] or s["people"]), "musicas": len(names),
        "pessoas": sum(1 for v in per.values() if v > 0), "posicoes": sum(1 for v in out["posTotals"].values() if v > 0),
        "mediaMus": r1(sum(sbd) / len(sd)) if sd else 0, "mediaPes": r1(sum(pbd[i] for i in pdx) / len(pdx)) if pdx else 0,
    }
    return out


def node_norm(m):
    out = {"songs": {s["name"]: [s["count"], s["first"], s["last"], s["maxstreak"], s["streaks"], s["maxGap"]] for s in m["songs"]}}
    out["pairs"] = {f"{p['name']}|{p['pos']}": [p["sundays"], p["pend"], p["neg"], p["last"], p["weeks"], p["tag"]] for p in m["pairs"]}
    out["posTotals"] = m["posTotals"]
    out["persons"] = {r["name"]: r["total"] for r in m["persons"]}
    out["heat"] = {h["name"]: [h["served"], h["streaks"]] for h in m["pplHeat"]}
    out["teams"] = {t["short"]: {"ns": sorted(t["notScheduled"]), "snm": sorted(t["schedNotMember"]),
                                 "cnt": {x["name"]: [x["n"], x["last"], x["nPos"]] for x in t["members"]},
                                 "sched": t["scheduled"], "total": t["total"], "unk": sorted(t["unknownPos"])} for t in m["teams"]}
    out["kpi"] = m["kpi"]
    return out


FIRST, LAST = SUN[0]["date"], SUN[-1]["date"]
ORC_FROM, ORC_TO = "2026-08-09", "2026-11-29"
CASES = {
    "defaults": {"from": FIRST, "to": LAST},
    # período dos arquivos de oráculo (regressão c); fixo para não mudar quando novos domingos entram
    "oraculo": {"from": ORC_FROM, "to": ORC_TO},
    "nov": {"from": "2026-11-01", "to": "2026-11-29"},
    "vocal": {"from": FIRST, "to": LAST, "team": "Vocal"},
    "banda_pos": {"from": FIRST, "to": LAST, "team": "Banda", "pos": ["MD", "Violão"]},
    "banda_baixo": {"from": FIRST, "to": LAST, "team": "Banda", "pos": ["Baixo"]},
    "guilherme": {"from": FIRST, "to": LAST, "q": "guilherme"},
    "livia_acento": {"from": FIRST, "to": LAST, "q": "LÍVIA"},
    "combo": {"from": "2026-09-13", "to": "2026-11-15", "team": "Vocal", "pos": ["Líder 1", "Tenor"], "q": "a"},
    "vazio": {"from": FIRST, "to": LAST, "q": "zzzz"},
    "um_domingo": {"from": "2026-10-04", "to": "2026-10-04"},
    "vocal_tenor": {"from": FIRST, "to": LAST, "team": "Vocal", "pos": ["Tenor"]},
    "todos_baixo": {"from": FIRST, "to": LAST, "pos": ["Baixo"]},
    "todos_guitarra": {"from": FIRST, "to": LAST, "pos": ["Guitarra"]},
    "todos_soprano": {"from": FIRST, "to": LAST, "pos": ["Soprano"]},
    "todos_baixo_soprano": {"from": FIRST, "to": LAST, "pos": ["Baixo", "Soprano"]},
}
PRESETS = {"tudo": ("2026-08-09", 18), "mes": ("2026-11-08", 5), "3m": ("2026-09-13", 13), "ano": ("2026-08-09", 18)}
req = dict(CASES)
for k in PRESETS:
    req["preset_" + k] = {"preset": k}
try:
    res = subprocess.run(["node", str(ROOT / "scripts/compute_cli.js"), str(DATA)], input=json.dumps(req), capture_output=True, text=True, check=True)
    NODE = json.loads(res.stdout)
except Exception as e:  # noqa
    print("falha ao executar node:", e, getattr(e, "stderr", ""))
    sys.exit(1)
for k, (first, n) in PRESETS.items():
    m = NODE["preset_" + k]
    if m["filters"]["from"] != first or m["n"] != n:
        bad("preset", k, m["filters"]["from"], m["n"])
for k, f in CASES.items():
    a, b = py_metrics(f), node_norm(NODE[k])
    for sec in a:
        if a[sec] != b[sec]:
            if isinstance(a[sec], dict):
                for kk in sorted(set(a[sec]) | set(b[sec])):
                    if a[sec].get(kk) != b[sec].get(kk):
                        bad("py-vs-node", k, sec, kk, a[sec].get(kk), b[sec].get(kk))
            else:
                bad("py-vs-node", k, sec)
print(f"(b) py x node: {len(CASES)} combinações de filtros + {len(PRESETS)} presets")
# filtro de posição sem time escolhido: só os times que têm alguma das posições aparecem
for _case, _want in (("todos_baixo", ["Banda"]), ("todos_soprano", ["Vocal"]), ("todos_baixo_soprano", ["Banda", "Vocal"])):
    _got = [t["short"] for t in NODE[_case]["teams"]]
    if _got != _want:
        bad("times por posição", _case, _got, _want)
# filtro de posição nos cartões dos times (valores esperados, calculados à parte)
def _team(case, short):
    return {t["short"]: t for t in NODE[case]["teams"]}[short]


_bx = _team("todos_baixo", "Banda")
# não membros que tocaram, com filtro de posição (desde 2026-12 Jhonatas entrou no time Banda; hoje não há não membros)
if _bx["schedNotMember"] != [] or _team("todos_guitarra", "Banda")["schedNotMember"] != []:
    bad("posição", "não membros tocados por posição", _bx["schedNotMember"], _team("todos_guitarra", "Banda")["schedNotMember"])
_baixo = sorted(n for n in {a["name"] for s in SUN for a in s["people"] if a["team"] == "Banda" and a["position"] == "Baixo" and a["status"] != "N"}
                if n in next(t for t in data["teams"] if t["short"] == "Banda")["members"])
if _baixo != ["Fabian Frasson", "Felipe Nunes", "João Pedro Alves", "Pedro Henrique Soares"]:
    bad("posição", "membros que já tocaram Baixo", _baixo)
if (_bx["total"], _bx["scheduled"], _bx["notScheduled"], _bx["unknownPos"]) != (4, 4, [], ["Brayan Smith"]):
    bad("posição", "Banda/Baixo", _bx["total"], _bx["scheduled"], _bx["notScheduled"], _bx["unknownPos"])
_vt = _team("vocal_tenor", "Vocal")
_vk = known_positions(next(t for t in data["teams"] if t["short"] == "Vocal"))
if _vt["total"] != sum(1 for v in _vk.values() if "Tenor" in v) or _vt["unknownPos"] != ["Pollyanna Sá"]:
    bad("posição", "Vocal/Tenor", _vt["total"], _vt["unknownPos"])
for _case, _team_n, _exp in (("defaults", "Banda", (20, 19, ["Brayan Smith"])), ("defaults", "Vocal", (27, 26, ["Pollyanna Sá"]))):
    _x = _team(_case, _team_n)
    if (_x["total"], _x["scheduled"], _x["notScheduled"]) != _exp or _x["unknownPos"]:
        bad("sem filtro de posição", _team_n, _x["total"], _x["scheduled"], _x["notScheduled"], _x["unknownPos"])

# ---------------------------------------------------------------- (c) regressão x relatório antigo
MES = {"Aug": 8, "Sept": 9, "Oct": 10, "Nov": 11}
iso = lambda s: f"2026-{MES[s.split()[0]]:02d}-{int(s.split()[1]):02d}"
if (ORACLE / "data_songs.json").exists():
    SJ = json.loads((ORACLE / "data_songs.json").read_text(encoding="utf-8"))
    PJ = json.loads((ORACLE / "data_positions.json").read_text(encoding="utf-8"))
    EV = json.loads((ORACLE / "data_events.json").read_text(encoding="utf-8"))
    TJ = json.loads((ORACLE / "data_teams.json").read_text(encoding="utf-8"))
    days = [iso(d) for d in SJ["days"]]
    M = NODE["oraculo"]
    if [d["date"] for d in M["days"]] != days:
        bad("oracle", "domingos")
    # músicas por domingo e por música
    sbd = [len(SJ["songs_by_day"][d]) for d in SJ["days"]]
    if M["songsByDay"] != sbd:
        bad("oracle", "songsByDay", M["songsByDay"], sbd)
    byname = {s["name"]: s for s in M["songs"]}
    plays = collections.defaultdict(list)
    for i, d in enumerate(SJ["days"]):
        for nm in set(SJ["songs_by_day"][d]):
            plays[nm].append(i)
    if set(plays) != set(byname):
        bad("oracle", "conjunto de músicas")
    for nm, pl in plays.items():
        s = byname.get(nm)
        if not s:
            continue
        if [i for i, v in enumerate(s["plays"]) if v] != pl:
            bad("oracle", "plays", nm)
        if s["streaks"] != streaks(pl):
            bad("oracle", "streak música", nm)
        if s["registered"] == (nm in SJ["text_only"]):
            bad("oracle", "registered", nm)
        gaps = [sweeks(days[a], days[b]) for a, b in zip(pl, pl[1:])]
        if (s["count"], s["first"], s["last"], s["maxGap"]) != (len(pl), pl[0], pl[-1], max(gaps) if gaps else None):
            bad("oracle", "stats música", nm)
    red = sorted(s["name"] for s in M["songs"] if not s["registered"])
    exp_red = sorted(["A Ele A Glória", "Arde Outra Vez", "Eu Navegarei", "Jesus Filho de Deus", "Jesus é o Rei",
                      "Nossa Esperança", "Quero Louvar-Te", "Tu És Soberano", "Tão Bom"])
    if red != exp_red:
        bad("oracle", "não cadastradas", red)
    # pessoas
    ass = collections.defaultdict(lambda: [""] * len(days))
    for a in PJ["assignments"]:
        ass[(a["name"], a["position"])][SJ["days"].index(a["day"])] = a["status"]
    pairs = {(p["name"], p["pos"]): p for p in M["pairs"]}
    if set(pairs) != set(ass):
        bad("oracle", "pares pessoa+posição")
    tot, per = collections.Counter(), collections.Counter()
    for k, cells in ass.items():
        p = pairs.get(k)
        sv = [i for i, c in enumerate(cells) if c in ("S", "?")]
        tot[k[1]] += len(sv)
        per[k[0]] += len(sv)
        if p and (p["sundays"], p["pend"], p["neg"], p["last"], p["cells"]) != (len(sv), cells.count("?"), cells.count("N"), sv[-1] if sv else None, cells):
            bad("oracle", "par", k)
        if p and p["weeks"] != ((sweeks(days[sv[-1]], days[-1])) if sv else None):
            bad("oracle", "semanas", k)
    if {k: v for k, v in M["posTotals"].items()} != {p: tot.get(p, 0) for p in data["position_order"]}:
        bad("oracle", "totais por posição")
    if {r["name"]: r["total"] for r in M["persons"]} != dict(per):
        bad("oracle", "totais por pessoa")
    heat = {h["name"]: h for h in M["pplHeat"]}
    for nm in {k[0] for k in ass}:
        sv = [i for i in range(len(days)) if any(c[i] in ("S", "?") for k, c in ass.items() if k[0] == nm)]
        if nm not in heat or heat[nm]["served"] != len(sv) or heat[nm]["streaks"] != streaks(sv):
            bad("oracle", "sequência pessoa", nm)
    # KPIs e times
    exp_kpi = {"domingos": 15, "musicas": 66, "pessoas": 42, "posicoes": 11, "mediaMus": 7.7, "mediaPes": 7.2}
    if M["kpi"] != exp_kpi:
        bad("oracle", "kpi", M["kpi"])
    tm = {t["short"]: t for t in M["teams"]}
    # Roster é um retrato atual (raw/teams.json), sem data de entrada: Jhonatas Almeida entrou no Banda depois de 29/11,
    # então para o Banda a comparação de membros e de "tocou sem ser membro" não se aplica a este período. Pulada e avisada.
    ROSTER_SKIP = {"Banda": "Jhonatas Almeida entrou no time depois de 29/11 (roster atual sem data de entrada)"}
    for tn, t in TJ["teams"].items():
        skip = tn in ROSTER_SKIP
        if tm[tn]["notScheduled"] != sorted(t["not_scheduled"]) or (not skip and tm[tn]["schedNotMember"] != sorted(t["scheduled_not_member"])):
            bad("oracle", "times", tn, tm[tn]["notScheduled"], tm[tn]["schedNotMember"])
        if not skip and sorted(m["name"] for m in tm[tn]["members"]) != sorted(t["members"]):
            bad("oracle", "membros", tn)
    for tn, why in ROSTER_SKIP.items():
        print(f"(c) pulado para {tn} (membros e não membros tocados): {why}")
    if tm["Banda"]["notScheduled"] != ["Brayan Smith"] or tm["Vocal"]["notScheduled"] != ["Pollyanna Sá", "Rafael Ribeiro"]:
        bad("oracle", "times (valores esperados)")
    if data["teams_without_members"] != TJ["note_empty_teams"]:
        bad("oracle", "times sem membros")
    evl = {d["label"]: d["events"] for d in M["days"] if d["events"]}
    if evl != EV or len(evl) != 3:
        bad("oracle", "eventos", evl)
    print("(c) regressão x relatório antigo: domingos, músicas, vermelhas, sequências, pares, totais, KPIs, times, eventos")
else:
    print("(c) oráculo ausente: pulado")

print(f"divergências: {len(mm)}")
for x in mm[:40]:
    print("  ", x)
sys.exit(1 if mm else 0)
