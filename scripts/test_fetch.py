#!/usr/bin/env python3
"""Testes offline de scripts/fetch_pco.py e scripts/review_issue.py.  Uso: python3 -I scripts/test_fetch.py

Uma camada HTTP falsa (fetch_pco.http_get) serve respostas no formato da API do Planning Center, sintetizadas
a partir de raw/. Tudo roda em cópias temporárias; o raw/ real nunca é alterado e nada acessa a rede.
"""
import json
import shutil
import sys
import tempfile
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_data as bd  # noqa: E402
import fetch_pco as fp  # noqa: E402
import ingest_pco as ing  # noqa: E402
import review_issue as ri  # noqa: E402

ROOT = ing.ROOT
ST = json.loads((ROOT / "raw" / "config.json").read_text(encoding="utf-8"))["service_type_id"]
TEMPLATE_ID = "90000001"
EXTRA_TITLE = "Hino Surpresa Novo"
PAGE = 3
fails = []


def check(cond, msg):
    if not cond:
        fails.append(msg)
        print("FALHA:", msg)


def j(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


class FakePCO:
    """Servidor falso: serve /plans (paginado), items, team_members, teams e teams/{id}/people."""

    def __init__(self, raw, extra_item=None):
        self.docs = {f.stem: j(f) for f in sorted((raw / "plans").glob("*.json"))}
        self.teams = j(raw / "teams.json")["teams"]
        self.team_id = {t["name"]: t["id"] for t in self.teams}
        self.extra_item = extra_item  # (plan_id, título) acrescentado como item de texto
        self.calls = []
        self.fail_once = {}  # trecho do path -> [(status, headers)]
        last = max(self.docs)
        plans = [(d, doc["plan_id"], doc["title"] or None, len(doc["people"]), len(doc["items"])) for d, doc in self.docs.items()]
        # plano-modelo duplicado na última data: só cabeçalhos e itens fixos, sem pessoas
        self.template_items = [{"item_type": "header", "title": "LOUVOR E ADORAÇÃO"}, {"item_type": "item", "title": "Regressiva"},
                               {"item_type": "item", "title": "Encerramento e Benção"}]
        plans.append((last, TEMPLATE_ID, None, 0, len(self.template_items)))
        self.plans = sorted(plans, key=lambda x: (x[0], int(x[1])), reverse=True)

    def items_of(self, pid):
        if pid == TEMPLATE_ID:
            raw_items = self.template_items
        else:
            doc = next(d for d in self.docs.values() if d["plan_id"] == pid)
            raw_items = [{"item_type": it["type"], "title": it["title"]} for it in doc["items"]]
            if self.extra_item and self.extra_item[0] == pid:
                raw_items.append({"item_type": "item", "title": self.extra_item[1]})
        out = [{"type": "Item", "id": f"{pid}{i:03d}", "attributes": dict(a, sequence=i + 1)} for i, a in enumerate(raw_items)]
        return out[::-1]  # fora de ordem: o ingest ordena por sequence

    def people_of(self, pid):
        doc = next(d for d in self.docs.values() if d["plan_id"] == pid)
        code = {"confirmed": "C", "unconfirmed": "U", "declined": "D"}
        data = [{"type": "PlanPerson", "id": f"{pid}{i}", "attributes": {"name": x["name"], "status": code[x["status"]], "team_position_name": x["position"]},
                 "relationships": {"team": {"data": {"type": "Team", "id": self.team_id[x["team"]]}}}} for i, x in enumerate(doc["people"])]
        inc = [{"type": "Team", "id": t["id"], "attributes": {"name": t["name"]}} for t in self.teams]
        return {"data": data, "included": inc}

    def page(self, rows, query, path):
        off = int(query.get("offset", ["0"])[0])
        chunk = rows[off:off + PAGE]
        links = {}
        if off + PAGE < len(rows):
            links["next"] = f"{fp.BASE}{path}?" + urllib.parse.urlencode({**{k: v[0] for k, v in query.items()}, "offset": off + PAGE})
        return {"links": links, "data": chunk}

    def get(self, url):
        sp = urllib.parse.urlsplit(url)
        path, q = sp.path.replace("/services/v2", ""), urllib.parse.parse_qs(sp.query)
        self.calls.append(path)
        for frag, lst in self.fail_once.items():
            if frag in path and lst:
                st, hdr = lst.pop(0)
                return st, hdr, b"{}"
        if path == f"/service_types/{ST}/plans":
            check(q.get("filter") == ["past"] and q.get("order") == ["-sort_date"], "params de plans")
            rows = [{"type": "Plan", "id": pid, "attributes": {"sort_date": d + "T12:30:00Z", "title": t, "plan_people_count": pc, "items_count": ic}}
                    for d, pid, t, pc, ic in self.plans]
            return self.ok(self.page(rows, q, path))
        if path.endswith("/items"):
            return self.ok({"links": {}, "data": self.items_of(path.split("/")[-2])})
        if path.endswith("/team_members"):
            check(q.get("include") == ["team"], "include=team em team_members")
            return self.ok(self.people_of(path.split("/")[-2]))
        if path == f"/service_types/{ST}/teams":
            return self.ok({"links": {}, "data": [{"type": "Team", "id": t["id"], "attributes": {"name": t["name"]}} for t in self.teams]})
        if path.startswith("/teams/") and path.endswith("/people"):
            t = next(t for t in self.teams if t["id"] == path.split("/")[2])
            return self.ok({"links": {}, "data": [{"type": "Person", "id": f"{t['id']}-{k}", "attributes": {"full_name": m}} for k, m in enumerate(t["members"])]})
        return 404, {}, b"{}"

    @staticmethod
    def ok(obj):
        return 200, {}, json.dumps(obj, ensure_ascii=False).encode()


def install(fake):
    fp.http_get = fake.get
    sleeps = []
    fp._sleep = sleeps.append
    return sleeps


def tmp_raw(tmp, drop=(), drop_events=()):
    raw = Path(tmp) / "raw"
    shutil.copytree(ROOT / "raw", raw)
    for d in drop:
        (raw / "plans" / f"{d}.json").unlink()
    ev = j(raw / "events.json")
    for d in drop_events:
        ev.pop(d, None)
    ing.write_json(raw / "events.json", ev)
    return raw


def build(raw, out):
    bd.RAW, bd.OUT = raw, out
    bd.errors.clear(), bd.warnings.clear(), bd.review.clear()
    rc = bd.main()
    return rc, j(out)


def test_http(tmp):
    sleeps = []
    fp._sleep = sleeps.append
    seq = [(429, {"Retry-After": "7"}, b""), (503, {}, b""), (200, {}, b'{"ok": 1}')]
    fp.http_get = lambda url: seq.pop(0)
    check(fp.get_json(fp.BASE + "/x") == {"ok": 1}, "429 e 503 seguidos de sucesso")
    check(sleeps == [7.0, 4], f"espera: Retry-After depois de backoff ({sleeps})")
    sleeps.clear()
    n = []
    fp.http_get = lambda url: (n.append(1), (500, {}, b""))[1]
    try:
        fp.get_json(fp.BASE + "/x")
        check(False, "5xx persistente deveria falhar")
    except fp.FetchError as e:
        check("5 tentativas" in str(e), "mensagem após 5 tentativas")
    check(len(n) == 5 and len(sleeps) == 4, "5 tentativas, 4 esperas")
    n.clear()
    fp.http_get = lambda url: (n.append(1), (401, {}, b""))[1]
    try:
        fp.get_json(fp.BASE + "/x")
        check(False, "401 deveria falhar")
    except fp.FetchError as e:
        check("401" in str(e), "401 reportado")
    check(len(n) == 1, "401 não é repetido")

    def boom(url):
        raise TimeoutError("t")
    fp.http_get = boom
    sleeps.clear()
    try:
        fp.get_json(fp.BASE + "/x")
        check(False, "timeout persistente deveria falhar")
    except fp.FetchError:
        pass
    check(len(sleeps) == 4, "timeout repete com espera")
    try:
        fp.get_json("https://example.com/x")
        check(False, "host externo recusado")
    except fp.FetchError:
        pass


def test_pipeline_clean(tmp):
    raw = tmp_raw(tmp, drop=["2026-12-06"])
    fake = FakePCO(ROOT / "raw")
    fake.fail_once["/items"] = [(429, {"Retry-After": "1"})]  # um 429 no meio do pipeline
    sleeps = install(fake)
    res = fp.run(Path(tmp) / "resp", today="2026-12-07", root=raw)
    check(res["status"] == 0, "status do ingest")
    check(res["dates"] == ["2026-11-22", "2026-11-29", "2026-12-06"], f"datas {res['dates']}")
    check(sleeps == [1.0], f"429 respeitou Retry-After ({sleeps})")
    plans_calls = [c for c in fake.calls if c == f"/service_types/{ST}/plans"]
    check(len(plans_calls) == 3, f"3 páginas de planos ({len(plans_calls)})")
    check(not any("2026" in c for c in fake.calls), "sem chamadas inesperadas")
    for f in (ROOT / "raw" / "plans").glob("*.json"):
        check(j(raw / "plans" / f.name) == j(f), f"plano {f.stem} igual ao raw esperado")
    check(sorted(x.name for x in (raw / "plans").glob("*.json")) == sorted(x.name for x in (ROOT / "raw" / "plans").glob("*.json")), "mesmos arquivos")
    check(j(raw / "teams.json") == j(ROOT / "raw" / "teams.json"), "teams.json igual")
    check(j(raw / "plans" / "2026-12-06.json")["plan_id"] != TEMPLATE_ID, "plano-modelo duplicado descartado")
    # portão: tudo limpo
    rc, data = build(raw, Path(tmp) / "site" / "data.json")
    check(rc == 0 and data["review"] == [], "build limpo sem review")
    g = ri.gate(data, j(raw / "events.json"), j(raw / "config.json"), raw, "2026-11-29")
    check(not g["blocked"] and not g["info"] and g["body"] is None, "portão limpo")


def test_gate_review(tmp):
    real = j(ROOT / "raw" / "plans" / "2026-12-06.json")["plan_id"]
    raw = tmp_raw(tmp, drop=["2026-12-06"], drop_events=["2026-12-06"])
    fake = FakePCO(ROOT / "raw", extra_item=(real, EXTRA_TITLE))
    install(fake)
    fp.run(Path(tmp) / "resp", today="2026-12-07", root=raw)
    rc, data = build(raw, Path(tmp) / "site" / "data.json")
    check(rc == 0 and data["review"] == [{"date": "2026-12-06", "title": EXTRA_TITLE}], f"review {data['review']}")
    g = ri.gate(data, j(raw / "events.json"), j(raw / "config.json"), raw, "2026-11-29", today="2026-12-07")
    body = g["body"]
    check(g["blocked"], "portão bloqueia")
    check(body and EXTRA_TITLE in body and "2026-12-06" in body, "item e data no corpo")
    check(f"https://services.planningcenteronline.com/plans/{real})" in body, "link do plano")
    check("text_song_aliases" in body and "non_song_items" in body and "raw/events.json" in body, "instruções")
    check("Possíveis eventos especiais" in body and "Natal" in body, "sugestão de evento")
    check(ri.ISSUE_TITLE == "Atualização de dados: itens para revisar", "título da issue")
    # só sugestões: não bloqueia
    clean = dict(data, review=[])
    g2 = ri.gate(clean, j(raw / "events.json"), j(raw / "config.json"), raw, "2026-11-29")
    check(not g2["blocked"] and g2["info"] and "não foi publicada" not in g2["body"], "sugestões não bloqueiam")
    # falha do check
    g3 = ri.gate(clean, {"2026-12-06": ["x"]}, j(raw / "config.json"), raw, "2026-11-29", check_log="divergências: 3")
    check(g3["blocked"] and "divergências: 3" in g3["body"], "falha do check bloqueia")
    s = ri.summary_md(data, {"period": {"last": "2026-11-29"}, "songs": {}})
    check("2026-12-06" in s and "Músicas novas" in s, "resumo")


def main():
    before = {f: f.read_bytes() for f in (ROOT / "raw").rglob("*") if f.is_file()}
    for t in (test_http, test_pipeline_clean, test_gate_review):
        with tempfile.TemporaryDirectory() as tmp:
            t(tmp)
    after = {f: f.read_bytes() for f in (ROOT / "raw").rglob("*") if f.is_file()}
    check(before == after, "raw/ real alterado")
    print(f"falhas: {len(fails)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
