#!/usr/bin/env python3
"""Portão de classificação e resumo da atualização semanal.  Somente biblioteca padrão.

Subcomandos (usados por .github/workflows/atualizar-dados.yml):
  gate     decide se a atualização pode ser publicada e gera o corpo da issue de revisão
  summary  escreve o resumo (Markdown) para $GITHUB_STEP_SUMMARY

Não chama o GitHub: o workflow usa `gh` com os arquivos gerados aqui.
"""
import argparse
import json
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLAN_URL = "https://services.planningcenteronline.com/plans/{}"
ISSUE_TITLE = "Atualização de dados: itens para revisar"


def _load(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _fold(s):
    s = unicodedata.normalize("NFD", str(s))
    return "".join(c for c in s if not unicodedata.combining(c)).casefold()


def _cell(s):
    return str(s).replace("|", "\\|").replace("\n", " ").strip()


def plan_ids_for_date(raw, date):
    """ids dos planos da data: kept_plan_ids de .pending.json, senão plan_id do arquivo gravado."""
    raw = Path(raw)
    pend = _load(raw / ".pending.json", {}) or {}
    ids = (pend.get(date) or {}).get("kept_plan_ids")
    if not ids:
        doc = _load(raw / "plans" / f"{date}.json", {}) or {}
        ids = [doc["plan_id"]] if doc.get("plan_id") else []
    return [str(i) for i in ids]


def suggest_events(data, events, cfg, since):
    """Domingos depois de `since` fora de events.json cujo título ou itens casam com special_event_hints."""
    hints = [(h, _fold(h)) for h in cfg.get("special_event_hints", [])]
    raw = Path(data.get("_raw", ROOT / "raw"))
    out = []
    for s in data.get("sundays", []):
        d = s["date"]
        if d <= (since or "") or d in events:
            continue
        doc = _load(raw / "plans" / f"{d}.json", {}) or {}
        texts = [("título do plano", s.get("title") or doc.get("title") or "")]
        texts += [("item", it.get("title") or "") for it in doc.get("items", []) if it.get("type") != "header"]
        found = {}
        for where, t in texts:
            for h, hf in hints:
                if t and hf in _fold(t):
                    found.setdefault(h, (where, t))
        if found:
            out.append({"date": d, "matches": [{"hint": h, "where": w, "text": t} for h, (w, t) in found.items()]})
    return out


def render_issue(review, links, suggestions, build_log=None, check_log=None, today=""):
    """Corpo da issue em Markdown (pt-BR). `links`: data -> lista de ids de plano."""
    L = []
    blocked = bool(review or build_log or check_log)
    if blocked:
        L.append(f"A atualização semanal de dados{f' ({today})' if today else ''} **não foi publicada**: "
                 "há pendências que precisam de decisão humana. Nada foi commitado.")
    else:
        L.append("A atualização semanal foi publicada normalmente, mas há possíveis eventos especiais para conferir.")
    if build_log:
        L += ["", "## Falha ao gerar `site/data.json`", "", "```", build_log.strip()[-3000:], "```"]
    if check_log:
        L += ["", "## `scripts/check.py` não terminou com `divergências: 0`", "", "```", check_log.strip()[-3000:], "```"]
    if review:
        L += ["", "## Itens para revisar", "", "| Data | Item | Plano |", "|---|---|---|"]
        for r in review:
            ids = links.get(r["date"]) or []
            plan = ", ".join(f"[{i}]({PLAN_URL.format(i)})" for i in ids) or "-"
            L.append(f"| {r['date']} | {_cell(r['title'])} | {plan} |")
        L += ["", "### Como resolver", "",
              "Edite `raw/config.json` (pelo GitHub ou numa sessão do Claude, seguindo o UPDATE.md) para cada item:", "",
              "- se for uma **música**: adicione o título em `text_song_aliases` (`\"título no plano\": \"nome canônico\"`);",
              "- se **não** for música (aviso, oração, apresentação etc.): adicione o título em `non_song_items`;",
              "- se for um evento especial, registre a data em `raw/events.json` (ignore os tipos de `ignored_event_kinds`).", "",
              "Depois, rode de novo o workflow: Actions -> Atualizar dados -> Run workflow. "
              "Quando tudo passar, esta issue é fechada automaticamente."]
    if suggestions:
        L += ["", "## Possíveis eventos especiais", "",
              "Sugestões automáticas (nada foi adicionado). Se forem eventos reais, inclua a data em `raw/events.json`; "
              "senão, ignore.", ""]
        for s in suggestions:
            ids = links.get(s["date"]) or []
            plan = " ".join(f"([plano]({PLAN_URL.format(i)}))" for i in ids)
            what = "; ".join(f"{m['hint']} ({m['where']}: \"{_cell(m['text'])}\")" for m in s["matches"])
            L.append(f"- **{s['date']}**: {what} {plan}".rstrip())
    return "\n".join(L) + "\n"


def gate(data, events, cfg, raw, prev_last, build_log=None, check_log=None, today=""):
    """Retorna dict: blocked, info, body (None se nada a reportar), review, suggestions."""
    review = (data or {}).get("review", []) if data else []
    sugg = []
    if data:
        data = dict(data, _raw=str(raw))
        sugg = suggest_events(data, events, cfg, prev_last)
    dates = {r["date"] for r in review} | {s["date"] for s in sugg}
    links = {d: plan_ids_for_date(raw, d) for d in dates}
    blocked = bool(review or build_log or check_log)
    body = render_issue(review, links, sugg, build_log, check_log, today) if (blocked or sugg) else None
    return {"blocked": blocked, "info": bool(sugg) and not blocked, "body": body, "review": review, "suggestions": sugg}


def summary_md(data, prev, status_lines=()):
    prev_songs = set((prev or {}).get("songs", {}))
    since = ((prev or {}).get("period") or {}).get("last") or ""
    new = [s for s in data["sundays"] if s["date"] > since]
    L = ["## Atualização semanal dos dados", ""]
    L.append("**Novos domingos:** " + (", ".join(f"{s['date']} ({len(s['songs'])} músicas, {len(s['people'])} escalas)" for s in new) or "nenhum"))
    added = sorted({sg["name"] for s in data["sundays"] for sg in s["songs"]} - prev_songs)
    L.append("")
    L.append("**Músicas novas:** " + (", ".join(added) or "nenhuma"))
    unreg = sorted({sg["name"] for s in new for sg in s["songs"] if not data["songs"][sg["name"]]["registered"]})
    L.append("")
    L.append("**Novas não cadastradas:** " + (", ".join(unreg) or "nenhuma"))
    warns = [w for w in data.get("warnings", []) if not w.startswith("item não classificado")]
    L += ["", f"**Avisos ({len(warns)}):**"] + [f"- {w}" for w in warns]
    L += list(status_lines)
    return "\n".join(L) + "\n"


def _read(path):
    return Path(path).read_text(encoding="utf-8") if path and Path(path).exists() else ""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gate")
    g.add_argument("--prev", help="site/data.json de antes da atualização")
    g.add_argument("--build-status", type=int, default=0)
    g.add_argument("--check-status", type=int, default=0)
    g.add_argument("--build-log")
    g.add_argument("--check-log")
    g.add_argument("--today", default="")
    g.add_argument("--out", required=True, help="arquivo Markdown da issue (só criado se houver o que reportar)")
    g.add_argument("--github-output")
    s = sub.add_parser("summary")
    s.add_argument("--prev")
    s.add_argument("--blocked", default="false")
    a = ap.parse_args(argv)
    data = _load(ROOT / "site" / "data.json")
    prev = _load(a.prev) if a.prev else None
    if a.cmd == "summary":
        extra = ["", "**Publicação bloqueada**: ver a issue de revisão."] if a.blocked == "true" else []
        print(summary_md(data, prev, extra) if data else "Sem data.json.")
        return 0
    prev_last = ((prev or {}).get("period") or {}).get("last") or ""
    build_log = _read(a.build_log) if a.build_status else None
    check_log = _read(a.check_log) if (a.check_status and not a.build_status) else None
    if build_log is not None and not build_log.strip():
        build_log = f"build_data.py terminou com código {a.build_status}"
    if check_log is not None and not check_log.strip():
        check_log = f"check.py terminou com código {a.check_status}"
    res = gate(data if not a.build_status else None, _load(ROOT / "raw" / "events.json", {}),
               _load(ROOT / "raw" / "config.json", {}), ROOT / "raw", prev_last, build_log, check_log, a.today)
    if res["body"]:
        Path(a.out).write_text(res["body"], encoding="utf-8")
    out = f"blocked={str(res['blocked']).lower()}\ninfo={str(res['info']).lower()}\n"
    if a.github_output:
        with open(a.github_output, "a", encoding="utf-8") as f:
            f.write(out)
    print(out, end="")
    for r in res["review"]:
        print(f"revisar: {r['date']} '{r['title']}'")
    return 0


if __name__ == "__main__":
    sys.exit(main())
