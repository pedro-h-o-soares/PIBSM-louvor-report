#!/usr/bin/env python3
"""Testes de scripts/ingest_pco.py.  Uso: python3 -I scripts/test_ingest.py  (não faz parte do check.py).

Usam cópias temporárias de raw/ e as respostas reais em /home/claude/pco/*.json (itens de planos);
sem essa pasta, os testes de itens são pulados. O raw/ real nunca é alterado.
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ingest_pco as ing  # noqa: E402

ROOT = ing.ROOT
PCO = Path("/home/claude/pco")
PLANS = {  # plan_id -> data
    "91033505": "2026-08-09", "91033514": "2026-08-16", "91033515": "2026-08-23", "91411599": "2026-08-23",
    "91411601": "2026-08-30", "91411638": "2026-09-06", "91411639": "2026-09-13", "91411640": "2026-09-20",
    "91411641": "2026-09-27", "91411642": "2026-10-04", "91411643": "2026-10-11", "91411644": "2026-10-18",
    "91411645": "2026-10-25", "91411646": "2026-11-01", "91411647": "2026-11-08", "91411648": "2026-11-15",
    "91411649": "2026-11-22", "91411660": "2026-11-29"}
fails = []


def check(cond, msg):
    if not cond:
        fails.append(msg)
        print("FALHA:", msg)


def j(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def setup(tmp):
    tmp = Path(tmp)
    shutil.copytree(ROOT / "raw", tmp / "raw")
    shutil.rmtree(tmp / "raw" / "plans")
    (tmp / "raw" / "plans").mkdir()
    return tmp / "raw"


def wrap(obj):
    return json.dumps([{"type": "text", "text": json.dumps(obj, ensure_ascii=False)}])


def plan_resp(people_counts):
    data = []
    for pid, d in PLANS.items():
        sd = d + ("T03:00:00Z" if d < "2026-09-20" else "T12:30:00Z")
        n = len(j(ROOT / "raw" / "plans" / f"{d}.json")["items"])
        data.append({"type": "Plan", "id": pid, "attributes": {
            "dates": "x", "sort_date": sd, "title": None, "items_count": n if pid != "91411599" else 5,
            "plan_people_count": people_counts.get(pid, 0)}})
    return {"data": data}


def test_parsing():
    r = {"data": [1]}
    s = json.dumps(r)
    for text in (wrap(r), s, s + "\n\n" + s, s + s, wrap(r) + "\n" + s):
        out = ing.parse_text(text)
        check(all(x == r for x in out) and len(out) == (1 if text in (wrap(r), s) else 2), f"parse {text[:20]!r}")
    wrapper_multi = json.dumps([{"type": "text", "text": s + "\n" + s}])
    check(len(ing.parse_text(wrapper_multi)) == 2, "wrapper com várias respostas")


def test_items_people_teams(tmp):
    raw = setup(tmp)
    cur = {f.stem: j(f) for f in (ROOT / "raw" / "plans").glob("*.json")}
    counts = {d["plan_id"]: len(d["people"]) for d in cur.values()}
    pend = Path(tmp) / "plans.json"
    pend.write_text(wrap(plan_resp(counts)), encoding="utf-8")
    ing.cmd_plans([str(pend)], today="2026-12-06", root=raw)
    pending = j(raw / ".pending.json")
    check(sorted(pending) == sorted(set(PLANS.values())), "datas pendentes")
    check(pending["2026-08-23"]["plan_ids"] == ["91033515", "91411599"], "ids 08-23")
    files = sorted(PCO.glob("*.json"))
    if files:
        ing.cmd_items([str(f) for f in files], root=raw)
        for d in PLANS.values():
            got = j(raw / "plans" / f"{d}.json")
            check(got["items"] == cur[d]["items"], f"itens {d}")
            check(got["date"] == d, f"date {d}")
        check(j(raw / "plans" / "2026-08-23.json")["plan_id"] == "91033515", "plan_id 08-23")
    else:
        print("(sem /home/claude/pco: itens pulados)")
        for d in set(PLANS.values()):
            ing.write_json(raw / "plans" / f"{d}.json", {"plan_id": "1", "date": d, "title": "", "items": cur[d]["items"], "people": []})
            pending[d]["items_ok"] = True
        ing.write_json(raw / ".pending.json", pending)
    teams = j(ROOT / "raw" / "teams.json")
    id2 = {t["name"]: t["id"] for t in teams["teams"]}
    dates = sorted(set(PLANS.values()))
    by_date = {v: k for k, v in PLANS.items() if k != "91411599"}
    # JSON (com include team) para algumas datas, em arquivos separados (uma chamada por plano)
    jd = [d for d in dates if cur[d]["people"]][:4]
    cd = [d for d in dates if cur[d]["people"] and d not in jd]
    jfiles = []
    for d in jd:
        data = [{"type": "PlanPerson", "id": str(i), "attributes": {"name": x["name"], "status": x["status"], "team_position_name": x["position"]},
                 "relationships": {"plan": {"data": {"id": by_date[d]}}, "team": {"data": {"id": id2[x["team"]]}}}}
                for i, x in enumerate(cur[d]["people"])]
        inc = [{"type": "Team", "id": id2[n], "attributes": {"name": n}} for n in id2]
        f = Path(tmp) / f"pp-{d}.json"
        f.write_text(wrap({"data": data, "included": inc}) if d != jd[0] else json.dumps({"data": data, "included": inc}), encoding="utf-8")
        jfiles.append(str(f))
    ing.cmd_people(jfiles, root=raw)
    # compacto para as demais (com ids de time, nomes e sinais S/?/N misturados)
    sym = {"confirmed": "S", "unconfirmed": "?", "declined": "N"}
    lines = ["# comentário"]
    for k, d in enumerate(cd):
        for x in cur[d]["people"]:
            team = id2[x["team"]] if k % 2 else x["team"]
            st = sym[x["status"]] if k % 2 else x["status"]
            lines.append(f"{by_date[d]}|{x['name']}|{x['position']}|{st}|{team}")
    lines.append(f"91033505|-")
    cf = Path(tmp) / "pp.txt"
    cf.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ing.cmd_people([str(cf)], root=raw)
    key = lambda x: (x["name"], x["team"], x["position"], x["status"])
    for d in dates:
        got = j(raw / "plans" / f"{d}.json")["people"]
        check(sorted(got, key=key) == sorted(cur[d]["people"], key=key), f"pessoas {d}")
    check(ing.cmd_status(root=raw) == 0, "status ok")
    ing.cmd_finish(root=raw)
    check(not (raw / ".pending.json").exists(), "finish")
    # teams: ida e volta
    inc, data = [], []
    for t in teams["teams"]:
        refs = []
        for k, m in enumerate(t["members"]):
            pid = f"{t['id']}-{k}"
            inc.append({"type": "Person", "id": pid, "attributes": {"full_name": m}})
            refs.append({"type": "Person", "id": pid})
        data.append({"type": "Team", "id": t["id"], "attributes": {"name": t["name"]}, "relationships": {"people": {"data": refs}}})
    tf = Path(tmp) / "teams.json"
    tf.write_text(wrap({"data": data, "included": inc}), encoding="utf-8")
    (raw / "teams.json").unlink()
    ing.cmd_teams([str(tf)], today=teams["fetched_at"], root=raw)
    check(j(raw / "teams.json") == teams, "teams ida e volta")
    # sem teams.json prévio o short vem de analysis_teams/nome; erro de status
    check(ing.cmd_plans([str(pend)], today="2026-12-06", root=raw) is not None, "replans")
    check(ing.cmd_status(root=raw) == 1, "status falha com itens pendentes")


def main():
    before = {f: f.read_bytes() for f in (ROOT / "raw").rglob("*") if f.is_file()}
    test_parsing()
    with tempfile.TemporaryDirectory() as tmp:
        test_items_people_teams(tmp)
    after = {f: f.read_bytes() for f in (ROOT / "raw").rglob("*") if f.is_file()}
    check(before == after, "raw/ real alterado")
    print(f"falhas: {len(fails)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
