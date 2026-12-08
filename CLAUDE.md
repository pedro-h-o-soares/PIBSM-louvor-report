# PIBSM louvor report

Site estático (pasta `site/`) com o report de escalas e músicas do louvor, gerado a partir dos dados do Planning Center em `raw/`.

- Atualização de dados: automática e semanal pelo workflow `.github/workflows/atualizar-dados.yml`; se ele abrir a issue "Atualização de dados: itens para revisar", resolva em `raw/config.json`/`raw/events.json` e rode o workflow de novo. Procedimento manual/plano B: **UPDATE.md** à risca.
- Nunca edite `site/data.json` à mão; gere com `python3 -I scripts/build_data.py`.
- Regras de classificação (músicas em texto, eventos especiais, Coral, nomes) ficam em `raw/config.json` e `raw/events.json`.
- Antes de qualquer push: `python3 -I scripts/check.py` deve terminar com `divergências: 0`.
