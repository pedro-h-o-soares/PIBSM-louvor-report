#!/usr/bin/env python3
"""Busca os dados na API do Planning Center (Services v2) e ingere em raw/.  Somente biblioteca padrão.

Uso: python3 -I scripts/fetch_pco.py [--today AAAA-MM-DD] [--dry-run]

Autenticação: HTTP Basic com PCO_APP_ID / PCO_SECRET (Personal Access Token), lidos do ambiente.
Toda a interpretação das respostas é de scripts/ingest_pco.py (plans -> items -> people -> teams -> status);
este módulo só baixa, ajusta o que a API não traz (plan_id nos itens, relationships.plan, status C/U/D)
e grava as respostas brutas em out_dir.

--dry-run roda o pipeline inteiro numa cópia temporária de raw/ (nada é gravado no repositório).
"""
import argparse
import base64
import datetime
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ingest_pco as ing  # noqa: E402

BASE = "https://api.planningcenteronline.com/services/v2"
HOST_PREFIX = "https://api.planningcenteronline.com/"
TIMEOUT = 30
MAX_ATTEMPTS = 5
MAX_WAIT = 120
OVERLAP_DAYS = 21
API_STATUS = {"c": "confirmed", "u": "unconfirmed", "d": "declined"}


class FetchError(Exception):
    pass


# ------------------------------------------------------------------ camada HTTP
def _auth_header():
    app, secret = os.environ.get("PCO_APP_ID", ""), os.environ.get("PCO_SECRET", "")
    if not app or not secret:
        raise FetchError("defina PCO_APP_ID e PCO_SECRET no ambiente")
    return "Basic " + base64.b64encode(f"{app}:{secret}".encode()).decode()


def http_get(url):
    """Uma requisição GET. Retorna (status, headers, corpo_bytes); erros de rede propagam como OSError."""
    req = urllib.request.Request(url, headers={"Authorization": _auth_header(), "Accept": "application/json",
                                               "User-Agent": "pibsm-louvor-report"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read()


def _sleep(sec):
    time.sleep(sec)


def _retry_after(headers, default):
    for k, v in headers.items():
        if k.lower() == "retry-after":
            try:
                return min(max(float(v), 0), MAX_WAIT)
            except ValueError:
                break
    return default


def get_json(url):
    """GET com retentativas: 429 (Retry-After), 5xx e erros de rede com backoff; no máximo MAX_ATTEMPTS tentativas."""
    if not url.startswith(HOST_PREFIX):
        raise FetchError("URL fora de api.planningcenteronline.com recusada")
    last = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        backoff = min(2 ** attempt, MAX_WAIT)
        try:
            status, headers, body = http_get(url)
        except (OSError, TimeoutError) as e:  # URLError, timeout, conexão
            last = f"{type(e).__name__}"
            status, headers, body = None, {}, b""
        if status == 200:
            try:
                return json.loads(body.decode("utf-8"))
            except ValueError:
                raise FetchError(f"resposta não é JSON: {_path(url)}")
        if status is not None:
            last = f"HTTP {status}"
            if status == 429:
                backoff = _retry_after(headers, backoff)
            elif status < 500:
                hint = " (credenciais inválidas ou sem acesso ao Services)" if status in (401, 403) else ""
                raise FetchError(f"HTTP {status} em {_path(url)}{hint}")
        if attempt < MAX_ATTEMPTS:
            print(f"  {last} em {_path(url)}; nova tentativa em {backoff:g}s ({attempt}/{MAX_ATTEMPTS})", file=sys.stderr)
            _sleep(backoff)
    raise FetchError(f"falha após {MAX_ATTEMPTS} tentativas em {_path(url)}: {last}")


def _path(url):
    return urllib.parse.urlsplit(url).path.replace("/services/v2", "") or "/"


def url_for(path, **params):
    q = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    return f"{BASE}{path}" + (f"?{q}" if q else "")


def pages(url):
    """Gera cada página (dict), seguindo links.next."""
    seen = set()
    while url:
        if url in seen:
            raise FetchError("paginação em laço")
        seen.add(url)
        r = get_json(url)
        yield r
        url = (r.get("links") or {}).get("next")


def fetch_all(url):
    """Todas as páginas de url fundidas em uma resposta {data, included}."""
    data, included = [], []
    for r in pages(url):
        data += r.get("data") or []
        included += r.get("included") or []
    return {"data": data, "included": included}


# ------------------------------------------------------------------ etapas
def save(out_dir, name, obj):
    f = Path(out_dir) / name
    f.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    return str(f)


def fetch_plans(st, cutoff, out_dir):
    """Planos passados, do mais recente para trás, até uma página só com datas anteriores a cutoff."""
    files = []
    url = url_for(f"/service_types/{st}/plans", filter="past", order="-sort_date", per_page=25)
    for n, r in enumerate(pages(url), 1):
        files.append(save(out_dir, f"plans-{n}.json", r))
        dates = [ing.plan_date(d.get("attributes", {})) for d in r.get("data") or []]
        if not dates or max(dates) < cutoff:
            break
    return files


def fetch_items(st, pid, out_dir):
    """Itens de um plano; a API não traz plan_id nos atributos, então é injetado."""
    r = fetch_all(url_for(f"/service_types/{st}/plans/{pid}/items", per_page=100))
    for d in r["data"]:
        d.setdefault("attributes", {})["plan_id"] = str(pid)
    return save(out_dir, f"items-{pid}.json", r)


def fetch_people(st, pid, out_dir):
    r = fetch_all(url_for(f"/service_types/{st}/plans/{pid}/team_members", per_page=100, include="team"))
    for d in r["data"]:
        a, rel = d.setdefault("attributes", {}), d.setdefault("relationships", {})
        rel.setdefault("plan", {"data": {"type": "Plan", "id": str(pid)}})
        s = str(a.get("status", "")).strip()
        a["status"] = API_STATUS.get(s.casefold(), s)  # a API devolve C/U/D
    return save(out_dir, f"people-{pid}.json", r)


def fetch_teams(st, out_dir):
    """Monta a resposta que `ingest_pco.py teams` entende: Team com relationships.people + Person em included."""
    teams = fetch_all(url_for(f"/service_types/{st}/teams", per_page=100))["data"]
    data, included, seen = [], [], set()
    for t in teams:
        tid = str(t["id"])
        refs = []
        for pr in fetch_all(url_for(f"/teams/{tid}/people", per_page=100))["data"]:
            refs.append({"type": "Person", "id": str(pr["id"])})
            if pr["id"] not in seen:
                seen.add(pr["id"])
                included.append({"type": "Person", "id": str(pr["id"]), "attributes": pr.get("attributes") or {}})
        data.append({"type": "Team", "id": tid, "attributes": t.get("attributes") or {},
                     "relationships": {"people": {"data": refs}}})
    return save(out_dir, "teams.json", {"data": data, "included": included})


# ------------------------------------------------------------------ pipeline
def run(out_dir, today=None, root=None):
    """Baixa, grava respostas em out_dir e ingere em root (padrão raw/). Retorna dict com resumo."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    p = ing.paths(root)
    cfg = ing.read_json(p["config"])
    st = cfg["service_type_id"]
    today = ing.today_br(today)
    existing = sorted(f.stem for f in p["plans"].glob("*.json")) if p["plans"].exists() else []
    latest = existing[-1] if existing else cfg.get("start_date", "1970-01-01")
    cutoff = (datetime.date.fromisoformat(latest) - datetime.timedelta(days=OVERLAP_DAYS)).isoformat()

    print(f"1/5 planos (a partir de {cutoff})")
    ing.cmd_plans(fetch_plans(st, cutoff, out_dir), today, root)
    pending = ing.read_json(p["pending"])
    plan_ids = [str(i) for e in pending.values() for i in e["plan_ids"]]
    counts = {str(i): c for e in pending.values() for i, c in e["people_count"].items()}

    print(f"2/5 itens de {len(plan_ids)} plano(s)")
    ing.cmd_items([fetch_items(st, pid, out_dir) for pid in plan_ids], root)

    print("3/5 pessoas")
    pfiles = [fetch_people(st, pid, out_dir) for pid in plan_ids if counts.get(pid)]
    empty = [pid for pid in plan_ids if not counts.get(pid)]
    if empty:  # planos sem escala: marca explicitamente (limpa pessoas antigas)
        f = out_dir / "people-empty.txt"
        f.write_text("\n".join(f"{pid}|-" for pid in empty) + "\n", encoding="utf-8")
        pfiles.append(str(f))
    if pfiles:
        ing.cmd_people(pfiles, root)

    print("4/5 times")
    ing.cmd_teams([fetch_teams(st, out_dir)], today, root)

    print("5/5 conferência")
    status = ing.cmd_status(root)
    return {"dates": sorted(pending), "plan_ids": plan_ids, "status": status}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--today", help="AAAA-MM-DD (padrão: hoje em America/Sao_Paulo)")
    ap.add_argument("--dry-run", action="store_true", help="roda numa cópia temporária de raw/; nada é gravado no repositório")
    a = ap.parse_args(argv)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            root = None
            if a.dry_run:
                root = Path(tmp) / "raw"
                shutil.copytree(ing.RAW, root)
            res = run(Path(tmp) / "responses", a.today, root)
        if a.dry_run:
            print("dry-run: nada foi gravado em raw/")
    except (FetchError, ing.IngestError) as e:
        print("ERRO:", e, file=sys.stderr)
        return 1
    print(f"datas processadas: {', '.join(res['dates']) or '-'}")
    if res["status"]:
        print("ERRO: alguma data ficou sem itens (ver tabela acima)", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
