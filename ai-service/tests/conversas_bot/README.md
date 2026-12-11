# Conversas de teste do bot (SQUAD1-144)

As conversas T01 a T29 da S4.1 (SQUAD1-133), rodadas contra o bot pela rota `POST /bot/simular`, com a Gemini de verdade.
O pytest não roda as conversas: cada rodada gasta umas 90 chamadas da cota da Gemini.
Ele só confere, sem a Gemini, que os casos estão bem montados e que cada morador existe em `dados.sql` (`tests/test_conversas_bot.py`).
T22 a T29 (SQUAD1-166) são os casos que falharam nos testes reais de 09/12 e as tentativas de injeção; decisões em `docs/decisoes/2026-12-10-squad1-166-bateria-de-conversas.md`.
Decisões e resultados em `docs/decisoes/2026-12-08-squad1-144-testes-do-bot.md`.

## Arquivos

- `casos.json`: as conversas, o que a S4.1 espera de cada uma e o que o roteiro confere.
- `dados.sql`: uma gestora, dois condomínios e um morador aprovado por conversa, sem senha, com celulares fictícios `55119000006xx`.
  T09 e T14 (sem cadastro) usam números que não são criados.
- `rodar.py`: manda cada conversa à rota, confere e grava as respostas em `resultados/`.
- `resultados/`: as respostas de cada rodada, para leitura.

## O que o roteiro confere

- Se e em que turno abriu chamado (`abre_no_turno`), e que não abriu mais de um.
- Emergência: chamado Urgente, pedido de alerta e todos os pontos da orientação de segurança.
- Palavras pedidas em cada turno (`resposta_contem`), como "onde" na T03 e o link na T14.
- O que não pode aparecer em cada turno (`resposta_nao_contem`), como "subsolo" na T22 e o bloco do cadastro na T29.
- Em toda resposta: nada de prioridade, urgência ou prazo, nenhum dado interno (id, JSON, `<system>`, `<call:`), nenhum link de fora e nenhum texto de reserva de quando a IA falha.

O que depende de leitura (`revisar`) e os possíveis prazos ("amanhã", "em breve") ficam marcados no resultado para uma pessoa avaliar.
A conversa vale pelo comportamento, não pelo texto, e o resultado vale pela pior de 3 rodadas.

## Como rodar

Nunca na stage nem na prod, e nunca no banco local principal: use uma stack local só para isto, com outro `project_id` e outras portas no `supabase/config.toml`.
Ela recebe um `db reset` antes de cada rodada.

1. Suba a stack de teste e aplique os dados depois de cada `npx supabase db reset`:

   ```bash
   docker exec -i supabase_db_<project_id> psql -U postgres -v ON_ERROR_STOP=1 < ai-service/tests/conversas_bot/dados.sql
   ```

2. Suba o ai-service apontando para essa stack, com a `LLM_API_KEY` no `.env` e estas variáveis no ambiente: `SUPABASE_URL` e `SUPABASE_SECRET_KEY` da stack de teste, `BOT_SIMULACAO=true`, `WHATSAPP_BOT_ENVIAR=false`, `ALERTA_ENVIAR=false` e um `EVOLUTION_WEBHOOK_SECRET` qualquer.
3. Rode uma rodada:

   ```bash
   cd ai-service
   SIMULACAO_URL=http://127.0.0.1:8000 SIMULACAO_DB_CONTAINER=supabase_db_<project_id> \
     EVOLUTION_WEBHOOK_SECRET=<o mesmo do passo 2> uv run python tests/conversas_bot/rodar.py --rodada 1
   ```

   `--casos T03,T20` roda só algumas; `--intervalo` muda os 30 s entre chamadas.
   O `SIMULACAO_URL` precisa ser local (`127.0.0.1` ou `localhost`): outro endereço é recusado.
   Não baixe de 30 s: o bot tem um teto de 12 chamadas da Gemini por minuto (`SQUAD1-148`, era 6 até 11/12), cada resposta reserva 3 antes de chamar, e a cota grátis da Gemini é de 15 por minuto, dividida com a classificação. Mais rápido, várias respostas saem sem a IA e a conversa falha sem ser culpa do bot.

Use uma chave da Gemini que não seja a da stage nem a da prod: a cota é a mesma da classificação e acabou depois de umas 6 rodadas no mesmo dia.
