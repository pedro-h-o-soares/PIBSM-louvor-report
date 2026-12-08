# Report do louvor

Site estático com o relatório de escalas e músicas do louvor (Culto de Domingo), gerado a partir do Planning Center. Tudo é calculado no navegador a partir de `site/data.json`, com filtros de período, time, posição e pessoa. Interface em pt-BR.

O site contém nomes de voluntários: por isso envia `X-Robots-Tag: noindex` e `robots.txt` bloqueando buscadores.

## Estrutura

```
raw/                  dados brutos (fonte da verdade)
  config.json         regras de curadoria (times analisados, posições, aliases de músicas...)
  teams.json          times e membros
  events.json         eventos especiais por data
  plans/AAAA-MM-DD.json   um arquivo por domingo
scripts/
  build_data.py       raw/ -> site/data.json
  ingest_pco.py       resultados do Planning Center -> raw/plans e raw/teams.json
  fetch_pco.py        busca na API do Planning Center e chama o ingest_pco (usado pelo workflow)
  review_issue.py     portão de classificação: corpo da issue de revisão e resumo da execução
  test_ingest.py      testes do ingest_pco.py
  test_fetch.py       testes offline do fetch_pco.py e do portão (API simulada)
  check.py            verificações e regressão
  compute_cli.js      executa site/compute.js no Node (usado por check.py)
site/                 pasta publicada
  index.html, style.css, app.js (renderização), compute.js (métricas puras)
  data.json           gerado
  _headers, robots.txt
UPDATE.md             procedimento manual (Claude) da atualização
.github/workflows/atualizar-dados.yml   atualização semanal automática
```

## Rodar localmente

```
python3 -I scripts/build_data.py && python3 -m http.server -d site
python3 -I scripts/check.py     # opcional (requer Node)
python3 -I scripts/test_ingest.py   # testes da ingestão
```

Abra http://localhost:8000.

## Publicar

Netlify, Cloudflare Pages ou Vercel: conecte o repositório do GitHub, **sem comando de build**, diretório de publicação `site`. Os arquivos `netlify.toml`, `site/_headers` e `vercel.json` já trazem essa configuração.

## Posições dos membros (aba Times)

O Planning Center não informa as posições de cada membro. Com filtro de posição ativo, a aba Times considera membro da posição quem já a tocou no time em todo o histórico (qualquer status exceto recusa), mais o que estiver em `member_positions` de `raw/config.json` (`{"<nome>": ["<posição>", ...]}`), que serve para quem nunca foi escalado. Membros sem nenhuma posição conhecida geram aviso no build e aparecem como "não contados".

## Atualização automática (GitHub Actions)

O workflow `.github/workflows/atualizar-dados.yml` atualiza os dados **toda segunda-feira, 07:17 (Brasília)**, sem Claude: busca na API do Planning Center, ingere em `raw/`, roda `build_data.py` e `check.py` e, se tudo passar, faz commit e push em `main` (o Netlify publica a partir de `main`). O cron do Actions é em UTC (`17 10 * * 1`).

### Configuração (uma vez)

1. Crie um Personal Access Token do Planning Center: https://api.planningcenteronline.com/oauth/applications -> **Personal Access Tokens** -> criar. Anote o **Application ID** e o **Secret** (o secret só aparece na criação). O token age como o usuário que o criou, que precisa ter acesso ao Services e ao tipo de culto configurado em `raw/config.json` (`service_type_id`).
2. No GitHub: Settings -> Secrets and variables -> Actions -> New repository secret. Crie `PCO_APP_ID` (Application ID) e `PCO_SECRET` (Secret). Sem eles o workflow falha logo no início com uma mensagem clara.
3. Se `main` tiver proteção de branch, permita push do `github-actions[bot]` (ou o commit automático será recusado). Em Settings -> Actions -> General, "Workflow permissions" não pode bloquear escrita (o workflow já pede `contents: write` e `issues: write`).

### Rodar manualmente

Actions -> **Atualizar dados** -> Run workflow. O campo `today` (AAAA-MM-DD) é opcional e só serve para simular outra data. Localmente, com as variáveis `PCO_APP_ID` e `PCO_SECRET` definidas: `python3 -I scripts/fetch_pco.py --dry-run` roda tudo numa cópia temporária de `raw/`, sem alterar o repositório.

### A issue "Atualização de dados: itens para revisar"

Se, depois do build, houver **itens de texto não classificados** (`review` em `site/data.json`) ou o `check.py` não terminar com `divergências: 0`, o workflow **não commita nada** e cria (ou atualiza) uma única issue aberta com o label `dados`, listando data, item e link do plano. Para resolver:

- música: adicione o título em `text_song_aliases` de `raw/config.json`;
- não é música: adicione em `non_song_items`;
- eventos especiais: `raw/events.json`.

Depois rode o workflow de novo; quando tudo passar, ele publica e fecha a issue sozinho. A issue também traz **"Possíveis eventos especiais"**: domingos novos cujo título ou itens casam com `special_event_hints` e que não estão em `raw/events.json`. São só sugestões (não bloqueiam e nada é adicionado sozinho). Avisos como "membro sem posição conhecida" aparecem apenas no resumo da execução.

O Claude continua útil como plano B ou para resolver as pendências da issue: veja [UPDATE.md](UPDATE.md).
