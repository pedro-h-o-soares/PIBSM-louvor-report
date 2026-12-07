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
  ingest_pco.py       resultados do Planning Center (MCP) -> raw/plans e raw/teams.json
  test_ingest.py      testes do ingest_pco.py
  check.py            verificações e regressão
  compute_cli.js      executa site/compute.js no Node (usado por check.py)
site/                 pasta publicada
  index.html, style.css, app.js (renderização), compute.js (métricas puras)
  data.json           gerado
  _headers, robots.txt
UPDATE.md             procedimento da atualização mensal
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

## Atualização dos dados

Mensal, por uma sessão agendada do Claude que busca os dados no Planning Center, grava os resultados em arquivos e deixa `scripts/ingest_pco.py` montar `raw/` (economiza tokens), roda `build_data.py` e `check.py` e faz push. O passo a passo está em [UPDATE.md](UPDATE.md).
