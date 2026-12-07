#!/usr/bin/env python3
"""Ingestão dos resultados do Planning Center (MCP) -> raw/.  Somente biblioteca padrão.

A sessão só salva os resultados das ferramentas em arquivos; este script monta
raw/plans/AAAA-MM-DD.json e raw/teams.json.

Uso: python3 -I scripts/ingest_pco.py [--today AAAA-MM-DD] <subcomando> ...
  plans  <arq>...        services_plans  -> raw/.pending.json (+ tabela e ids para o próximo passo)
  items  <arq>...        services_plan_items -> raw/plans/DATA.json (itens)
  people <arq>...        services_plan_people (JSON ou formato compacto) -> raw/plans/DATA.json (pessoas)
  teams  <arq>...        services_teams (include people) -> raw/teams.json
  status                 resumo por data pendente; sai com 1 se faltar itens
  finish                 apaga raw/.pending.json

Formato de cada arquivo de entrada: o envelope do harness [{"type":"text","text":"<json>"}],
o JSON puro, ou vários JSONs concatenados/um por linha.
Formato compacto de pessoas (uma por linha):  PLAN_ID|nome|posição|status|time
  status: confirmed/unconfirmed/declined ou S/?/N; time: id ou nome (completo ou curto).
  Linha só com "PLAN_ID" (ou "PLAN_ID|-") marca um plano sem pessoas. Linhas em branco e "#" são ignoradas.
"""
import argparse
import datetime
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "raw"
TZ_NAME = "America/Sao_Paulo"
STATUS_MAP = {"confirmed": "confirmed", "unconfirmed": "unconfirmed", "declined": "declined",
              "s": "confirmed", "?": "unconfirmed", "n": "declined"}


class IngestError(Exception):
    pass


# ------------------------------------------------------------------ utilidades
def paths(root=None):
    r = Path(root) if root else RAW
    return {"raw": r, "plans": r / "plans", "pending": r / ".pending.json", "teams": r / "teams.json",
            "config": r / "config.json"}


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1)


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump(obj), encoding="utf-8")


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        if default is not None:
            return default
        raise IngestError(f"arquivo ausente: {path}")


def decode_all(text):
    """Todos os valores JSON concatenados em text (tolera espaços/quebras entre eles)."""
    dec, i, n, out = json.JSONDecoder(), 0, len(text), []
    while True:
        while i < n and text[i] in " \t\r\n﻿":
            i += 1
        if i >= n:
            return out
        try:
            val, i = dec.raw_decode(text, i)
        except ValueError as e:
            raise IngestError(f"JSON inválido na posição {i}: {e}")
        out.append(val)


def _is_wrapper(x):
    return isinstance(x, dict) and x.get("type") == "text" and isinstance(x.get("text"), str) and "data" not in x


def unwrap(val):
    """Valor decodificado -> lista de respostas (dicts)."""
    if isinstance(val, list):
        out = []
        for x in val:
            out += unwrap(x)
        return out
    if _is_wrapper(val):
        return parse_text(val["text"])
    if isinstance(val, dict):
        return [val]
    raise IngestError(f"valor JSON inesperado: {type(val).__name__}")


def parse_text(text):
    out = []
    for v in decode_all(text):
        out += unwrap(v)
    return out


def load_responses(files):
    out = []
    for f in files:
        try:
            text = Path(f).read_text(encoding="utf-8")
        except OSError as e:
            raise IngestError(f"{f}: {e}")
        try:
            out += parse_text(text)
        except IngestError as e:
            raise IngestError(f"{f}: {e}")
    return out


def tz():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(TZ_NAME)
    except Exception:
        return None


def today_br(override=None):
    if override:
        return override
    z = tz()
    if z:
        return datetime.datetime.now(z).date().isoformat()
    return (datetime.datetime.utcnow() - datetime.timedelta(hours=3)).date().isoformat()


def plan_date(attrs):
    """sort_date (UTC) -> data em America/Sao_Paulo; fallback: texto 'dates'."""
    sd, z = attrs.get("sort_date"), tz()
    if sd and z:
        try:
            dt = datetime.datetime.fromisoformat(sd.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            return dt.astimezone(z).date().isoformat()
        except ValueError:
            pass
    txt = (attrs.get("dates") or "").split(" - ")[0].strip()
    for fmt in ("%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.datetime.strptime(txt, fmt).date().isoformat()
        except ValueError:
            pass
    if sd:
        return sd[:10]
    raise IngestError(f"plano sem data utilizável: {attrs}")


def load_pending(p):
    return read_json(p["pending"], default=None) if p["pending"].exists() else _no_pending()


def _no_pending():
    raise IngestError("raw/.pending.json ausente: rode 'plans' primeiro")


def plan_to_date(pending):
    m = {}
    for d, e in pending.items():
        for pid in e["plan_ids"]:
            m[str(pid)] = d
    return m


# ------------------------------------------------------------------ plans
def cmd_plans(files, today=None, root=None):
    p = paths(root)
    today = today_br(today)
    plans = {}
    for r in load_responses(files):
        for d in r.get("data", []) or []:
            a = d.get("attributes", {})
            plans[str(d["id"])] = {"date": plan_date(a), "title": a.get("title"),
                                   "items_count": a.get("items_count"), "people_count": a.get("plan_people_count")}
    if not plans:
        raise IngestError("nenhum plano na resposta")
    existing = sorted(f.stem for f in p["plans"].glob("*.json")) if p["plans"].exists() else []
    latest = existing[-1] if existing else ""
    redo = set(existing[-2:])
    pending = {}
    for pid, pl in sorted(plans.items(), key=lambda kv: (kv[1]["date"], int(kv[0]) if kv[0].isdigit() else 0)):
        d = pl["date"]
        if not ((d > latest and d <= today) or d in redo):
            continue
        e = pending.setdefault(d, {"plan_ids": [], "title": None, "items_count": {}, "people_count": {}})
        e["plan_ids"].append(pid)
        e["items_count"][pid] = pl["items_count"]
        e["people_count"][pid] = pl["people_count"]
        if e["title"] is None and pl["title"]:
            e["title"] = pl["title"]
    write_json(p["pending"], pending)
    print(f"hoje={today}  última gravada={latest or '-'}  pendentes={len(pending)}")
    print("data        plan_ids  título")
    for d, e in pending.items():
        print(f"{d}  {','.join(e['plan_ids'])}  {e['title'] or ''}")
    print("plan_ids:", ",".join(i for e in pending.values() for i in e["plan_ids"]))
    return pending


# ------------------------------------------------------------------ items
def load_rules(p):
    cfg = read_json(p["config"], default={})
    non = {" ".join(x.split()).casefold() for x in cfg.get("non_song_items", [])}
    pats = [re.compile(x, re.I) for x in cfg.get("non_song_patterns", [])]
    return non, pats


def is_template(items, people_count, rules):
    """Só cabeçalhos/itens fixos (sem 'song'), sem pessoas: modelo vazio."""
    non, pats = rules
    if people_count:
        return False
    for it in items:
        if it["type"] == "song":
            return False
        if it["type"] == "header":
            continue
        t = " ".join(it["title"].split())
        if t.casefold() in non or any(x.search(t) for x in pats):
            continue
        return False
    return True


def collect_items(responses):
    by_plan = {}
    for r in responses:
        for n, d in enumerate(r.get("data", []) or []):
            a = d.get("attributes", {})
            if "plan_id" not in a:
                continue
            by_plan.setdefault(str(a["plan_id"]), []).append(
                (a.get("sequence"), len(by_plan.get(str(a["plan_id"]), [])),
                 {"type": a.get("item_type") or "item", "title": (a.get("title") or "").strip()}))
    out = {}
    for pid, lst in by_plan.items():
        if all(s is not None for s, _, _ in lst):
            lst.sort(key=lambda x: (x[0], x[1]))
        out[pid] = [it for _, _, it in lst]
    return out


def cmd_items(files, root=None):
    p = paths(root)
    pending = load_pending(p)
    responses = load_responses(files)
    for r in responses:
        for m in r.get("plans", []) or []:
            if m.get("has_more"):
                raise IngestError(f"plano {m.get('plan_id')} tem mais páginas de itens (has_more): refaça com per_page maior/page_after")
    by_plan = collect_items(responses)
    rules = load_rules(p)
    done, warns = [], []
    for date, e in pending.items():
        ids = [str(i) for i in e["plan_ids"]]
        present = [i for i in ids if i in by_plan]
        if not present:
            continue
        for i in ids:
            if i not in by_plan:
                if (e["items_count"].get(i) or 0) > 0:
                    raise IngestError(f"plano {i} ({date}) sem itens nos arquivos, mas items_count={e['items_count'].get(i)}; inclua-o na mesma chamada")
                warns.append(f"{date}: plano {i} sem itens (items_count vazio)")
        have = [i for i in ids if i in by_plan]
        keep = [i for i in have if not is_template(by_plan[i], e["people_count"].get(i), rules)]
        if not keep:
            keep = [max(have, key=lambda i: len(by_plan[i]))]
        dropped = [i for i in have if i not in keep]
        items = [it for i in keep for it in by_plan[i]]
        f = p["plans"] / f"{date}.json"
        cur = read_json(f, default={}) if f.exists() else {}
        doc = {"plan_id": keep[0], "date": date,
               "title": e["title"] if e["title"] else (cur.get("title") or ""),
               "items": items, "people": cur.get("people", [])}
        if cur.get("title") is None and "title" in cur and not e["title"]:
            doc["title"] = None
        write_json(f, doc)
        e["kept_plan_ids"] = keep
        e["items_ok"] = True
        done.append((date, len(items), dropped))
    write_json(p["pending"], pending)
    for d, n, dr in done:
        print(f"{d}: {n} itens" + (f" (modelo descartado: {','.join(dr)})" if dr else ""))
    for w in warns:
        print("AVISO:", w)
    print(f"{len(done)} data(s) gravada(s)")
    return done


# ------------------------------------------------------------------ people
def team_maps(p, config=None):
    t = read_json(p["teams"], default={"teams": []}) if p["teams"].exists() else {"teams": []}
    ids = {str(x["id"]): x["name"] for x in t.get("teams", []) if "id" in x}
    alias = {}
    for x in t.get("teams", []):
        alias[x["name"].casefold()] = x["name"]
        if x.get("short"):
            alias[x["short"].casefold()] = x["name"]
    return ids, alias


def parse_people_json(responses, id2name):
    inc = dict(id2name)
    for r in responses:
        for x in r.get("included", []) or []:
            if x.get("type") == "Team":
                inc[str(x["id"])] = x["attributes"]["name"]
    out = []  # (plan_id, entry)
    for r in responses:
        for d in r.get("data", []) or []:
            if d.get("type") not in (None, "PlanPerson"):
                continue
            a, rel = d.get("attributes", {}), d.get("relationships", {})
            pid = ((rel.get("plan") or {}).get("data") or {}).get("id")
            tid = ((rel.get("team") or {}).get("data") or {}).get("id")
            if pid is None:
                raise IngestError(f"PlanPerson {d.get('id')} sem relationships.plan (use include team / confira o plano)")
            team = inc.get(str(tid)) if tid is not None else None
            if team is None:
                raise IngestError(f"time {tid} de '{a.get('name')}' desconhecido (use include: [\"team\"] ou atualize raw/teams.json)")
            st = STATUS_MAP.get(str(a.get("status", "")).strip().casefold())
            if st is None:
                raise IngestError(f"status inválido '{a.get('status')}' para {a.get('name')}")
            out.append((str(pid), {"name": " ".join(str(a.get("name", "")).split()), "team": team,
                                   "position": a.get("team_position_name") or "", "status": st}))
    return out


def parse_people_compact(text, id2name, alias):
    out, empty = [], []
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [x.strip() for x in line.split("|", 4)]  # o time pode conter "|"
        pid = parts[0]
        if not pid.isdigit():
            raise IngestError(f"linha {n}: plan_id inválido '{pid}'")
        if len(parts) == 1 or (len(parts) == 2 and parts[1] in ("", "-")):
            empty.append(pid)
            continue
        if len(parts) != 5:
            raise IngestError(f"linha {n}: esperado PLAN_ID|nome|posição|status|time, veio {len(parts)} campos")
        _, name, pos, st, team = parts
        s = STATUS_MAP.get(st.casefold())
        if s is None:
            raise IngestError(f"linha {n}: status inválido '{st}'")
        tn = id2name.get(team) or alias.get(team.casefold())
        if tn is None:
            raise IngestError(f"linha {n}: time desconhecido '{team}'")
        out.append((pid, {"name": " ".join(name.split()), "team": tn, "position": pos, "status": s}))
    return out, empty


def cmd_people(files, root=None):
    p = paths(root)
    pending = load_pending(p)
    id2name, alias = team_maps(p)
    entries, empty = [], []
    json_resps = []
    for f in files:
        try:
            text = Path(f).read_text(encoding="utf-8")
        except OSError as e:
            raise IngestError(f"{f}: {e}")
        if text.lstrip("﻿ \t\r\n")[:1] in ("[", "{"):
            json_resps += parse_text(text)
        else:
            en, em = parse_people_compact(text, id2name, alias)
            entries += en
            empty += em
    entries = parse_people_json(json_resps, id2name) + entries
    p2d = plan_to_date(pending)
    by_plan = {}
    for pid, e in entries:
        by_plan.setdefault(pid, []).append(e)
    for pid in empty:
        by_plan.setdefault(pid, [])
    skipped = [pid for pid in by_plan if pid not in p2d]
    for pid in skipped:
        print(f"AVISO: plano {pid} não está em .pending.json; ignorado")
    store = pending_store(pending)
    for pid, lst in by_plan.items():
        if pid in p2d:
            store.setdefault(p2d[pid], {})[pid] = lst
    summary = []
    for date, plans in store.items():
        e = pending[date]
        order = e["plan_ids"]
        people, seen = [], set()
        touched = any(pid in by_plan for pid in plans)
        for pid in order:
            for x in plans.get(pid, []):
                k = (x["name"], x["team"], x["position"], x["status"])
                if k not in seen:
                    seen.add(k)
                    people.append(x)
        if not touched:
            continue
        f = p["plans"] / f"{date}.json"
        if not f.exists():
            raise IngestError(f"{date}: rode 'items' antes de 'people' (raw/plans/{date}.json ausente)")
        doc = read_json(f)
        doc["people"] = people
        write_json(f, doc)
        e["people_ok"] = True
        summary.append((date, len(people)))
    write_json(p["pending"], pending)
    for d, n in sorted(summary):
        print(f"{d}: {n} pessoas")
    print(f"{len(summary)} data(s) atualizada(s)")
    return summary


def pending_store(pending):
    """Pessoas por data/plano guardadas no .pending (várias chamadas, um plano por chamada)."""
    store = {}
    for d, e in pending.items():
        store[d] = e.setdefault("people_by_plan", {})
    return store


# ------------------------------------------------------------------ teams
def cmd_teams(files, today=None, root=None):
    p = paths(root)
    responses = load_responses(files)
    cfg = read_json(p["config"], default={})
    shorts = cfg.get("analysis_teams", {})
    old = read_json(p["teams"], default={"teams": []}) if p["teams"].exists() else {"teams": []}
    old_short = {str(t["id"]): t.get("short") for t in old.get("teams", []) if "id" in t}
    people = {}
    for r in responses:
        for x in r.get("included", []) or []:
            if x.get("type") == "Person":
                people[str(x["id"])] = (x.get("attributes") or {}).get("full_name") or (x.get("attributes") or {}).get("name")
    teams, warns = [], []
    for r in responses:
        for d in r.get("data", []) or []:
            if d.get("type") not in (None, "Team"):
                continue
            name = d["attributes"]["name"]
            tid = str(d["id"])
            short = shorts.get(name) or old_short.get(tid) or name
            members = []
            for ref in ((d.get("relationships") or {}).get("people") or {}).get("data") or []:
                nm = people.get(str(ref["id"]))
                if nm is None:
                    warns.append(f"{name}: pessoa {ref['id']} sem nome em included")
                else:
                    members.append(nm)
            teams.append({"id": tid, "name": name, "short": short, "members": members})
    if not teams:
        raise IngestError("nenhum time na resposta")
    write_json(p["teams"], {"fetched_at": today_br(today), "teams": teams})
    for w in warns:
        print("AVISO:", w)
    print("teams.json:", "; ".join(f"{t['short']}={len(t['members'])}" for t in teams))
    return teams


# ------------------------------------------------------------------ status / finish
def cmd_status(root=None):
    p = paths(root)
    pending = load_pending(p)
    bad = False
    print("data        itens  pessoas  arquivo  situação")
    for d, e in pending.items():
        f = p["plans"] / f"{d}.json"
        doc = read_json(f, default={}) if f.exists() else {}
        n_it, n_pe = len(doc.get("items", [])), len(doc.get("people", []))
        miss = not f.exists() or n_it == 0 or not e.get("items_ok")
        bad |= miss
        pc = sum(x or 0 for x in e.get("people_count", {}).values())
        note = "FALTA items" if miss else ("pessoas não ingeridas" if pc and not e.get("people_ok") else "ok")
        print(f"{d}  {n_it:5d}  {n_pe:7d}  {'sim' if f.exists() else 'não':7s}  {note}")
    return 1 if bad else 0


def cmd_finish(root=None):
    p = paths(root)
    if p["pending"].exists():
        p["pending"].unlink()
        print("raw/.pending.json removido")
    else:
        print("nada a remover")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--today", help="AAAA-MM-DD (testes)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("plans", "items", "people", "teams"):
        sub.add_parser(c).add_argument("files", nargs="+")
    sub.add_parser("status")
    sub.add_parser("finish")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "plans":
            cmd_plans(a.files, a.today)
        elif a.cmd == "items":
            cmd_items(a.files)
        elif a.cmd == "people":
            cmd_people(a.files)
        elif a.cmd == "teams":
            cmd_teams(a.files, a.today)
        elif a.cmd == "status":
            return cmd_status()
        else:
            cmd_finish()
    except IngestError as e:
        print("ERRO:", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
