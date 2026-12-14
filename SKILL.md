---
name: sync-curated-content
description: Controla o serviço de conteúdo curado (container `sync-raindrop` na VPS): sync raindrop, status, retry, undo e backfill do que entra na wiki.
metadata:
  author: Lucas Saldanha Werneck <lucas@2olhares.com>
  tags: [raindrop, curated-content, wiki, vault, vps]
---

# sync-curated-content

## Purpose

Controlar, pelo chat, o serviço que transforma os itens salvos no Raindrop em conhecimento no vault: ver o status, forçar uma rodada, reprocessar um item, desfazer um lote e varrer o histórico.

## When to use

Use SEMPRE que o usuário disser "sync raindrop", "sync curated", "curated content", "conteúdo curado", "status do raindrop", "o que entrou na wiki", "retry raindrop", "undo lote", "backfill raindrop", ou pedir para checar, forçar, reprocessar ou desfazer a sincronização de conteúdo curado.

## Prerequisites

- Acesso SSH à VPS pelo alias `nova` (`ssh nova` funciona sem senha).
- Container `sync-raindrop` rodando em `/opt/sync-raindrop/app`, com os segredos em `/secrets/.env` (ver `.env.example`).
- Para o `backfill` sem `--dry-run`: poder parar e subir o serviço com `docker compose`.

Nome anterior: `sync-raindrop` (renomeada em 2026-09-16; Raindrop passou a ser uma fonte entre outras). O container na VPS continua chamado `sync-raindrop`.

Serviço que roda como container Docker na VPS `nova` (`/opt/sync-raindrop/app`, gerenciado por `docker compose`). Ele lê os itens salvos no Raindrop, captura o conteúdo, destila com Claude e grava no vault (`raw/curated/` + claims na wiki). Este skill não roda nada localmente — só chama o CLI do container via SSH e resume o resultado para o Lucas.

## Comandos (sempre via SSH, sempre este formato)

```
ssh nova "docker exec sync-raindrop sh -c 'set -a; . /secrets/.env; set +a; exec setpriv --reuid app --regid app --init-groups --inh-caps +setuid,+setgid --ambient-caps +setuid,+setgid python3 /app/bin/sync.py <comando> [args]'"
```

É a mesma troca de usuário do `entrypoint.sh`. Não use `gosu`: ele limpa as capabilities, e aí a queda para `app-fetch`/`app-claude` (lib/privs.py) falha.

As aspas duplas de fora são obrigatórias. O SSH junta os argumentos e o shell da VPS lê tudo de novo. Sem elas, as aspas simples somem: só o `set` roda no container (e imprime o ambiente dele) e o resto roda no host, onde `/secrets/.env` e o usuário `app` não existem.

- `status` — mostra o `status.md` mais recente (última rodada, pendências, erros, quota do Groq).
- `now` — na próxima volta do loop (até `poll_seconds`), destila o que já estiver capturado sem esperar o mínimo de itens nem a espera do lote. O teto diário de lotes e a trava de lotes inválidos continuam valendo.
- `retry <id>` — reenfileira um item do Raindrop pelo id (número obrigatório), zerando o contador de erro. Item já destilado é re-destilado, e as claims antigas dele na wiki são trocadas pelas novas (não somadas).
- `recapture <id>` — reabre o item e manda refazer a CAPTURA (raw novo), não só a destilação. Use quando o raw veio vazio ou errado; `retry` só reenfileira.
- `undo <run_id>` — desfaz um lote de destilação: tira da wiki as claims, as linhas do catálogo e do log e as páginas novas que o lote gravou (só nos arquivos que ninguém editou depois; os outros aparecem em `skipped`). Grava `r<id>.undoneN.json` em `raw/curated/_catalog/` para o item não voltar ao catálogo no lote seguinte. O raw capturado fica. Para destilar de novo, `retry <id>`.
- `backfill --all | --since AAAA-MM-DD [--dry-run] [--continue]` — varre o Raindrop (inteiro, ou desde a data) atrás de itens pendentes. `--dry-run` só mostra a contagem; sem `--continue` ele para a cada 20 itens processados (checkpoint) para o Lucas revisar a wiki antes de seguir. Sem `--dry-run`, o backfill pega o mesmo lock do serviço; com o serviço em loop ele recusa ("o lock está com outra instância") e sai com código 2. Para rodar: pare o serviço, rode o backfill num container avulso e suba o serviço de novo:
  `ssh nova "cd /opt/sync-raindrop/app && docker compose stop && docker compose run --rm sync-raindrop backfill --all; docker compose start"`
  (o `run` passa pelo `entrypoint.sh`, que já carrega os segredos e faz a troca de usuário).

Comando ou flag fora desta lista (ex.: `--bare`) dá erro, sem fallback silencioso. `run` e `once` também existem, mas são do próprio serviço (o loop do container e uma rodada síncrona de debug) — o serviço já roda em loop, não chame no dia a dia.

## Scripts

| Script | Onde roda | Para que serve |
|---|---|---|
| `bin/sync.py` | container | CLI do serviço: `status`, `now`, `retry`, `recapture`, `undo`, `backfill`, `run`, `once` |
| `bin/sync.sh` | container | atalho que só chama `bin/sync.py` com os mesmos argumentos |
| `deploy.sh` | Mac | envia o código para `/opt/sync-raindrop/app` na VPS (rsync) e sobe o container |
| `host/health-stale.sh` | VPS (cron) | grava `ok:false` no `health.json` público se ele parar de ser atualizado (mais de 20 min) |
| `host/teto.sh` | VPS | muda só `MAX_BATCHES_PER_DAY` no `.env` (`teto <N>`) ou volta ao valor anterior (`restaura`) |
| `hooks/curated-suggest.sh` | Mac | hook do Claude Code: sugere itens do catálogo relevantes ao prompt |

## Como usar

1. Rode o comando pedido via SSH.
2. Leia a saída e resuma para o Lucas em português simples: o que aconteceu, quantos itens, se teve erro.
3. Para "o que entrou na wiki" — em vez do CLI, leia `wiki/log/AAAA-MM_curated.md` (mês corrente) direto no vault e resuma as entradas novas.
4. Para investigar um item específico (por que não capturou, por que ficou em erro), olhe `raw/curated/_state/status.md` no vault — ele lista os últimos erros por id.
5. O catálogo de ferramentas/ideias fica em `wiki/ferramentas-e-ideias.md` — é a página que o serviço mantém a partir dos itens destilados.

## Nunca

- **Nunca editar arquivos em `raw/curated/`** — é saída automática do serviço; edição manual quebra o rastreamento de versão dele. Se algo estiver errado, use `retry` ou `undo`, não edite na mão.
- **Nunca rodar duas instâncias do serviço** — ele já roda como container único na VPS; não subir uma segunda cópia local ou remota.

## Error handling and validation

- Argumento inválido é recusado antes de rodar: `retry` e `recapture` exigem id numérico, `undo` exige o `run_id` do lote; comando ou flag desconhecido dá erro, sem fallback.
- Antes de `backfill` sem `--dry-run`, rode com `--dry-run` para ver a contagem de itens.
- Depois de qualquer comando, confira o resultado com `status` (ou `raw/curated/_state/status.md`) em vez de assumir que deu certo.
- Item que falha mais de `retry_max` vezes (3) ganha a tag `sr:erro` no Raindrop e fica registrado em `status.md`.

## Limitations

- O skill não roda nada no Mac: tudo passa por SSH para a VPS `nova`.
- `now`, `retry` e `recapture` só enfileiram o pedido; o serviço age na próxima volta do loop (até `poll_seconds`, 30 s).
- O teto de lotes por dia (`max_batches_per_day`, 12) e a trava de lotes inválidos continuam valendo mesmo com `now`.
- `undo` não apaga o raw capturado e deixa em `skipped` os arquivos que alguém editou depois.
- Fontes seguidas (newsletters, canais, criadores) ainda estão em design; só o Raindrop funciona hoje.

## Troubleshooting

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| Comando imprime o ambiente do container e nada mais | faltaram as aspas duplas de fora no `ssh nova "..."` | refazer com o formato da seção Comandos |
| `setuid`/`app-fetch` falha ao rodar | uso de `gosu`, que limpa as capabilities | usar `setpriv`, como no formato da seção Comandos |
| `backfill` diz "o lock está com outra instância" (código 2) | o serviço em loop segura o lock | parar o serviço, rodar o backfill em container avulso e subir o serviço de novo |
| Item com tag `sr:erro` | falhou `retry_max` vezes | ver o erro em `status.md`, depois `retry <id>` (ou `recapture <id>` se o raw veio vazio) |
| `status` mostra "sem status ainda" | o serviço ainda não terminou uma rodada | esperar um ciclo e repetir; se não mudar, ver `docker logs sync-raindrop` |
| Monitor externo avisa que o serviço parou | `health.json` ficou mais de 20 min sem atualizar | `ssh nova "cd /opt/sync-raindrop/app && docker compose ps"` e ver os logs |
