# Atualização mensal dos dados

Procedimento para a sessão agendada do Claude (ferramentas MCP do Planning Center). Executar na raiz do repositório. Use sempre `python3 -I`.

Parâmetros: `service_type_id` e `start_date` estão em `raw/config.json` (`service_type_id` = 1802198, "Culto de Domingo - PADRÃO").

## 1. Descobrir os planos novos

`services_plans` com `service_type_id`, `filter: "past"`, `order_by: "-sort_date"`, `per_page: 100`, `output_fields: ["id","title","sort_date","items_count","plan_people_count"]` (paginar com `page_after`).

- Última data já gravada: o maior nome em `raw/plans/*.json`.
- Planos novos = `sort_date` **depois** dessa data e **até hoje** (inclusive). Planos futuros (`filter` "future") nunca entram.
- Releia também os **2 últimos planos já gravados** (podem ter mudado depois).

Atenção:
- `title` costuma vir `null`; identifique o plano pela data. No JSON grave `"title": ""` se for nulo.
- Pode haver **mais de um plano na mesma data** (ocorreu em 2026-08-23: o segundo era um modelo vazio). Mescle: junte os `items` (na ordem) e as `people` dos planos da data, descartando duplicatas exatas; guarde o `plan_id` do plano com mais conteúdo.

## 2. Gravar `raw/plans/AAAA-MM-DD.json`

Para cada plano:

1. `services_plan_items` com `service_type_id`, `plan_ids` (lotes de até 25), `per_page: 50`, `output_fields: ["title","item_type"]`. Mapeie `item_type` -> `type` (`header`, `song`, `item`, `media`), mantendo a ordem.
2. `services_plan_people` com `service_type_id`, `plan_id`, `per_page: 100`, `output_fields: ["name","status","team_position_name"]`, `include: ["team"]`. Mapeie: `name` -> `name`; nome do time incluído -> `team` (nome completo, ex.: "Vocal | PIB Santa Mônica"); `team_position_name` -> `position`; `status` -> `status` (`confirmed`, `unconfirmed`, `declined`). Pagine se houver mais de 100.

Formato:

```json
{"plan_id": "91411646", "date": "2026-11-01", "title": "...",
 "items": [{"type": "song", "title": "Graças Dou"}],
 "people": [{"name": "...", "team": "...", "position": "...", "status": "confirmed"}]}
```

Planos que só têm itens de modelo (placeholders) e nenhuma pessoa **devem ser gravados mesmo assim**; aparecerão como "sem dados".

## 3. Atualizar `raw/teams.json`

`services_teams` com `service_type_id`, `include: ["people"]`, `per_page: 100`. Regrave `{"fetched_at": "<hoje>", "teams": [{"id","name","short","members":[nomes]}]}`. Mantenha o `short` existente (Banda, Vocal); para times novos use o nome. Times sem membros ficam com `members: []`.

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
