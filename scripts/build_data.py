#!/usr/bin/env python3
"""raw/ -> site/data.json  (somente biblioteca padrão).

Uso: python3 -I scripts/build_data.py
Sai com código != 0 se houver erro de esquema. Avisos não interrompem.
"""
import datetime
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "raw"
OUT = ROOT / "site" / "data.json"
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
STATUS = {"confirmed": "S", "unconfirmed": "?", "declined": "N"}
STATUS_RANK = {"S": 2, "?": 1, "N": 0}
VOICES = ["Soprano", "Contralto", "Tenor"]

errors, warnings, review = [], [], []


def err(msg):
    errors.append(msg)


def warn(msg):
    warnings.append(msg)


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        err(f"{path}: {e}")
        return None


def cf(s):
    return " ".join(str(s).split()).casefold()


def main():
    cfg = load(RAW / "config.json")
    teams_raw = load(RAW / "teams.json")
    events = load(RAW / "events.json")
    if errors:
        return finish(None)
    for k in ("analysis_teams", "position_map", "choir_overrides", "position_order", "team_positions",
              "name_fixes", "text_song_aliases", "registered_songs_extra", "non_song_items",
              "non_song_patterns", "special_event_hints"):
        if k not in cfg:
            err(f"config.json: chave ausente '{k}'")
    if errors:
        return finish(None)

    fixes = cfg["name_fixes"]
    fix = lambda n: fixes.get(" ".join(str(n).split()), " ".join(str(n).split()))
    analysis = cfg["analysis_teams"]  # nome completo -> curto
    pmap = cfg["position_map"]
    aliases = {cf(k): v for k, v in cfg["text_song_aliases"].items()}
    non_song = {cf(x) for x in cfg["non_song_items"]}
    patterns = [re.compile(p, re.I) for p in cfg["non_song_patterns"]]
    order = cfg["position_order"]

    # ---------- planos ----------
    files = sorted((RAW / "plans").glob("*.json"))
    if not files:
        err("raw/plans vazio")
    plans = []
    for p in files:
        d = load(p)
        if d is None:
            continue
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(d.get("date", ""))):
            err(f"{p.name}: campo 'date' inválido")
            continue
        if d["date"] != p.stem:
            err(f"{p.name}: date '{d['date']}' difere do nome do arquivo")
        if not isinstance(d.get("items"), list) or not isinstance(d.get("people"), list):
            err(f"{p.name}: 'items' e 'people' devem ser listas")
            continue
        if datetime.date.fromisoformat(d["date"]).weekday() != 6:
            warn(f"{d['date']}: não é domingo")
        plans.append(d)
    if errors:
        return finish(None)

    # ---------- músicas ----------
    registered = set(cfg["registered_songs_extra"])
    plan_songs = {}
    for pl in plans:
        got = {}  # nome -> linked(any)
        for it in pl["items"]:
            t, title = it.get("type"), (it.get("title") or "").strip()
            if not title:
                continue
            if t == "song":
                got[title] = True
                registered.add(title)
            elif t == "item":
                key = cf(title)
                if key in aliases:
                    got.setdefault(aliases[key], False)
                elif key in non_song or any(r.search(title) for r in patterns):
                    pass
                else:
                    review.append({"date": pl["date"], "title": title})
                    warn(f"item não classificado: {pl['date']} '{title}'")
        plan_songs[pl["date"]] = got

    # ---------- pessoas ----------
    def clean_pos(raw_pos):
        return pmap.get(raw_pos, raw_pos)

    voice_hist = {}
    for pl in plans:
        for x in pl["people"]:
            if x.get("team") in analysis and clean_pos(x.get("position")) in VOICES:
                voice_hist.setdefault(fix(x["name"]), Counter())[clean_pos(x["position"])] += 1

    def choir_position(name):
        h = voice_hist.get(name)
        if h:
            return sorted(h, key=lambda v: (-h[v], VOICES.index(v)))[0]
        if name in cfg["choir_overrides"]:
            return cfg["choir_overrides"][name]
        warn(f"Choir sem histórico nem override: '{name}' -> Tenor")
        return "Tenor"

    sundays, excluded = [], []
    for pl in plans:
        ppl = {}
        for x in pl["people"]:
            name = fix(x.get("name", ""))
            team = x.get("team")
            if x.get("status") not in STATUS:
                err(f"{pl['date']}: status inválido '{x.get('status')}' ({name})")
                continue
            if team not in analysis:
                excluded.append({"date": pl["date"], "name": name, "team": team, "position": x.get("position")})
                continue
            pos = clean_pos(x.get("position"))
            if pos == "__choir__":
                pos = choir_position(name)
            if pos not in order:
                warn(f"{pl['date']}: posição fora de position_order '{pos}' ({name})")
            st = STATUS[x["status"]]
            key = (name, pos, analysis[team])
            if key in ppl:
                warn(f"{pl['date']}: atribuição duplicada {name} · {pos}; mantido o melhor status")
                if STATUS_RANK[st] <= STATUS_RANK[ppl[key]]:
                    continue
            ppl[key] = st
        d = datetime.date.fromisoformat(pl["date"])
        songs = [{"name": n, "linked": l} for n, l in sorted(plan_songs[pl["date"]].items())]
        sundays.append({
            "date": pl["date"],
            "label": f"{d.day:02d}/{MESES[d.month - 1]}",
            "title": pl.get("title") or "",
            "songs": songs,
            "people": [{"name": n, "team": t, "position": p, "status": s}
                       for (n, p, t), s in sorted(ppl.items(), key=lambda kv: (kv[0][2], order.index(kv[0][1]) if kv[0][1] in order else 99, kv[0][0]))],
            "events": list((events or {}).get(pl["date"], [])),
        })
    sundays.sort(key=lambda s: s["date"])
    dates = {s["date"] for s in sundays}
    for k in (events or {}):
        if k not in dates:
            warn(f"events.json: data sem plano '{k}'")

    # ---------- times ----------
    teams_out, empty = [], []
    members_by_short = {}
    for t in teams_raw.get("teams", []):
        mem = []
        for m in t.get("members", []):
            m = fix(m)
            if m not in mem:
                mem.append(m)
        if t.get("name") in analysis:
            members_by_short[analysis[t["name"]]] = mem
        if not mem:
            empty.append(t.get("short") or t.get("name"))
    for full, short in analysis.items():
        if short not in members_by_short:
            warn(f"time de análise '{full}' ausente em teams.json")
        teams_out.append({"short": short, "members": members_by_short.get(short, [])})

    # posições conhecidas de cada membro: histórico completo (status != N) + config.member_positions
    extra = cfg.get("member_positions") or {}
    if not isinstance(extra, dict):
        err("config.json: 'member_positions' deve ser objeto")
        extra = {}
    extra = {fix(k): v for k, v in extra.items()}
    for k, v in extra.items():
        if not isinstance(v, list) or any(p not in order for p in v):
            err(f"config.json: member_positions['{k}'] deve ser lista de posições de position_order")
    for t in teams_out:
        known = {m: set() for m in t["members"]}
        for s in sundays:
            for a in s["people"]:
                if a["team"] == t["short"] and a["status"] != "N" and a["name"] in known:
                    known[a["name"]].add(a["position"])
        for m in known:
            known[m] |= {p for p in extra.get(m, []) if p in order}
        t["member_positions"] = {m: sorted(known[m], key=lambda p: order.index(p) if p in order else 99) for m in t["members"]}
        for m in t["members"]:
            if not known[m]:
                warn(f"membro sem posição conhecida: {t['short']} {m} — defina em raw/config.json member_positions")

    all_songs = {}
    for s in sundays:
        for sg in s["songs"]:
            all_songs[sg["name"]] = {"registered": sg["name"] in registered}
    for n in sorted(registered):
        pass  # extras sem execução não aparecem

    data = {
        "generated_at": datetime.date.today().isoformat(),
        "period": {"first": sundays[0]["date"], "last": sundays[-1]["date"]} if sundays else {"first": None, "last": None},
        "sundays": sundays,
        "songs": dict(sorted(all_songs.items())),
        "teams": teams_out,
        "excluded_teams_people": excluded,
        "teams_without_members": empty,
        "position_order": order,
        "team_positions": cfg["team_positions"],
        "review": review,
        "warnings": warnings,
    }
    validate(data)
    return finish(data)


def validate(d):
    def need(c, m):
        if not c:
            err("esquema: " + m)
    need(d["sundays"], "sem domingos")
    prev = ""
    for s in d["sundays"]:
        need(s["date"] > prev, f"domingos fora de ordem/duplicados em {s['date']}")
        prev = s["date"]
        for sg in s["songs"]:
            need(isinstance(sg["linked"], bool) and sg["name"] in d["songs"], f"música inválida {sg}")
        for p in s["people"]:
            need(p["status"] in ("S", "?", "N") and p["team"] in {t["short"] for t in d["teams"]}, f"pessoa inválida {p}")
    for t in d["teams"]:
        need(t["short"] in d["team_positions"], f"team_positions sem '{t['short']}'")


def finish(data):
    if data is not None and not errors:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        with open(OUT, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.write("\n")
        sd = data["sundays"]
        with_s = sum(1 for s in sd if s["songs"])
        with_p = sum(1 for s in sd if s["people"])
        print(f"OK: {len(sd)} domingos ({data['period']['first']} .. {data['period']['last']}); "
              f"{with_s} com músicas, {with_p} com pessoas; {len(data['songs'])} músicas "
              f"({sum(1 for v in data['songs'].values() if not v['registered'])} não cadastradas); "
              f"{sum(len(s['people']) for s in sd)} escalas; {len(data['excluded_teams_people'])} escalas de outros times excluídas")
    for w in warnings:
        print("AVISO:", w)
    if data is not None and data["review"]:
        print(f"ATENÇÃO: {len(data['review'])} item(ns) não classificado(s) — ver UPDATE.md passo 4")
    for e in errors:
        print("ERRO:", e, file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
