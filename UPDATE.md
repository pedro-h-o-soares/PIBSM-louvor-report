# Atualização dos dados

> **A atualização agora é semanal e automática**: o workflow `.github/workflows/atualizar-dados.yml` (GitHub Actions, segundas 07:17 BRT) busca no Planning Center, roda `build_data.py` e `check.py` e publica. É o caminho principal (veja o README, "Atualização automática"). Se houver itens não classificados, ele abre a issue "Atualização de dados: itens para revisar" e não publica nada. **O procedimento abaixo (sessão do Claude) fica como plano B** (Actions fora do ar, token expirado) **e para resolver as pendências da issue** (passos 4 a 8; depois de classificar, basta rodar o workflow de novo).

Procedimento para a sessão agendada do Claude (ferramentas MCP do Planning Center). Executar na raiz do repositório. Use sempre `python3 -I`.

Parâmetros: `service_type_id` e `start_date` estão em `raw/config.json` (`service_type_id` = 1802198, "Culto de Domingo - PADRÃO").

## Regras para economizar tokens

- A sessão **só salva** os resultados das ferramentas em arquivos; quem monta `raw/plans/*.json` e `raw/teams.json` é `scripts/ingest_pco.py`. Nunca escreva esses JSONs à mão.
- Use `per_page` e `output_fields` exatamente como abaixo. Nunca imprima nem faça `cat` de arquivos de `raw/` ou de resultados; os subcomandos já imprimem resumos curtos.
- Se o harness já salvou o resultado em arquivo (resultados grandes: o caminho aparece na mensagem), passe **esse caminho** ao script; nunca redigite resultados grandes. Aceita-se o envelope `[{"type":"text","text":"..."}]`, o JSON puro, ou vários JSONs concatenados no mesmo arquivo.
- Resultado pequeno que veio inline: salve em `/tmp/pco/<nome>.json` (`mkdir -p /tmp/pco`). Para `services_plan_people` inline, prefira o **formato compacto** (uma linha por pessoa, abaixo) em vez de reescrever o JSON.

## 1. Descobrir os planos novos

`services_plans` com `service_type_id`, `filter: "past"`, `order_by: "-sort_date"`, `per_page: 100`, `output_fields: ["id","title","sort_date","items_count","plan_people_count"]` (paginar com `page_after`; um arquivo por página). Salve em `/tmp/pco/plans.json` (ou use o arquivo do harness) e rode:

```
python3 -I scripts/ingest_pco.py plans /tmp/pco/plans.json [outras_páginas...]
```

O script converte `sort_date` para America/Sao_Paulo, escolhe as datas **depois** da última gravada em `raw/plans/` e **até hoje** (planos futuros nunca entram), mais as **2 últimas já gravadas** (podem ter mudado), grava `raw/.pending.json` e imprime a tabela `data  plan_ids  título` e a lista de ids (separados por vírgula) para o próximo passo.

- Pode haver **mais de um plano na mesma data** (ocorreu em 2026-08-23). O script mescla: junta itens e pessoas na ordem dos ids, descartando duplicatas exatas; um plano que só tem itens de modelo (cabeçalhos e itens de `non_song_items`/`non_song_patterns`, nenhuma música) e nenhuma pessoa é descartado quando há outro plano na data.
- `title` costuma vir `null`; o script grava `""`.

## 2. Itens e pessoas

1. `services_plan_items` com `service_type_id`, `plan_ids` = ids impressos no passo anterior (lotes de até 25), `per_page: 50`, `output_fields: ["title","item_type"]`. Salve cada resultado (ou use o caminho do harness) e rode:

   ```
   python3 -I scripts/ingest_pco.py items /tmp/pco/items1.json [/tmp/pco/items2.json ...]
   ```

   Todos os planos de uma mesma data devem estar na mesma chamada. Se um plano tiver mais páginas de itens (`has_more`), o script avisa com erro: busque o restante com `page_after` e passe todos os arquivos.
2. `services_plan_people`, **um plano por chamada** (só planos com `plan_people_count` > 0), com `service_type_id`, `plan_id`, `per_page: 100`, `output_fields: ["name","status","team_position_name"]`, `include: ["team"]` (paginar se houver mais de 100). Se o resultado foi salvo pelo harness, use o arquivo; se veio inline, escreva em `/tmp/pco/people.txt` no formato compacto, uma linha por pessoa (todos os planos podem ir no mesmo arquivo):

   ```
   PLAN_ID|nome|posição|status|time
   91411661|Max Vasconcellos|Líder 1|S|Vocal | PIB Santa Mônica
   ```

   `status`: `confirmed`/`unconfirmed`/`declined` ou `S`/`?`/`N`. `time`: nome completo, nome curto ("Vocal") ou id do time (o último campo pode conter `|`). Linhas `#` e em branco são ignoradas.

   ```
   python3 -I scripts/ingest_pco.py people /tmp/pco/people.txt /tmp/pco/people_91411660.json
   ```

   O tipo de arquivo (JSON ou compacto) é detectado automaticamente. Cada chamada substitui as pessoas dos planos citados.

Formato final gerado (referência, **não escreva à mão**):

```json
{"plan_id": "91411646", "date": "2026-11-01", "title": "...",
 "items": [{"type": "song", "title": "Graças Dou"}],
 "people": [{"name": "...", "team": "Vocal | PIB Santa Mônica", "position": "...", "status": "confirmed"}]}
```

Planos que só têm itens de modelo e nenhuma pessoa, sozinhos na data, **são gravados mesmo assim**; aparecerão como "sem dados".

## 3. Times e conferência

`services_teams` com `service_type_id`, `include: ["people"]`, `per_page: 100`; salve e rode:

```
python3 -I scripts/ingest_pco.py teams /tmp/pco/teams.json
python3 -I scripts/ingest_pco.py status
```

`teams` regrava `raw/teams.json` (`fetched_at` = hoje, `short` mantido de `analysis_teams`/valor existente, senão o nome; times sem membros ficam com `members: []`). `status` mostra itens e pessoas por data pendente e sai com 1 se alguma data ficou sem itens: corrija antes de seguir.

## 4. Classificar itens de texto

Rode `python3 -I scripts/build_data.py`. Cada linha `AVISO: item não classificado: <data> '<título>'` precisa ser resolvida em `raw/config.json`:

- O item está sob um cabeçalho LOUVOR E ADORAÇÃO, DEDICAÇÃO ou MENSAGEM e parece título de música: adicione em `text_song_aliases` (`"título no plano": "nome canônico"`). Canônico = título da música na biblioteca (`services_songs` com `title`) se existir; senão o título limpo, sem sufixos como " - <pessoa>".
- Caso contrário (aviso, oração, apresentação etc.): adicione em `non_song_items`.

Avisos `membro sem posição conhecida: <time> <nome>` (membro do time nunca escalado no histórico): o Planning não informa a posição de cada membro, então o filtro de posição da aba Times não consegue classificá-lo. Para atribuir posições a quem nunca foi escalado, adicione em `raw/config.json` a chave `member_positions`: `{"<nome>": ["<posição>", ...]}` (posições de `position_order`; vazio `{}` por padrão). Esses avisos não impedem o build.

Músicas lançadas só como texto aparecem em vermelho no site ("não cadastradas"). Se uma música virou cadastrada em planos posteriores, nada a fazer: o script detecta.

## 5. Eventos especiais (`raw/events.json`)

Chave = data ISO; valor = lista de rótulos. Inclua apenas o que combina com `special_event_hints` (Ceia do Senhor, teatro, coral/cantata, musical, batismo, gravação, datas comemorativas...), a partir do título do plano e dos itens. **Nunca** adicione os tipos de `ignored_event_kinds` (momento missionário, apresentação de bebês, apelo, vídeo das crianças, entrega de certificado, homenagem aos diáconos).

## 6. Gerar os dados

`python3 -I scripts/build_data.py` deve sair com código 0 e **sem** "item não classificado". Leia os demais avisos (posição desconhecida, membro sem posição conhecida -> `member_positions`, Choir sem histórico/override -> adicione em `choir_overrides`, nome a corrigir -> `name_fixes`).

## 7. Verificar

`python3 -I scripts/check.py` deve terminar com `divergências: 0`. (A parte de regressão contra o relatório antigo só roda se os arquivos de oráculo existirem.)

## 8. Publicar

Primeiro `python3 -I scripts/ingest_pco.py finish` (apaga `raw/.pending.json`, que também está no `.gitignore`). Depois:

```
git add -A
git commit -m "dados: atualização <mês/ano>"
git push origin main
```

## 9. Resumo ao usuário

Mensagem curta com: domingos adicionados, músicas novas, músicas novas não cadastradas, avisos, e qualquer item que tenha exigido decisão.

## Armadilhas

- `title` nulo nos planos; use a data.
- `sort_date` vem em UTC (ex.: `2026-08-09T03:00:00Z`). Converta para America/Sao_Paulo antes de tirar a data, ou use o campo `dates` ("August 9, 2026").
- Planos duplicados na mesma data: mesclar.
- Nunca incluir planos futuros.
- Apenas os times de `analysis_teams` entram na análise; os demais (ex.: Comunicação/Som) ficam em `excluded_teams_people`.
- Posição "Choir" é reclassificada pela voz mais frequente da pessoa.
- Nomes digitados errados no Planning: corrigir em `name_fixes`, nunca nos arquivos de `raw/plans`.
