# Disparo e registro do alerta urgente (SQUAD1-106)

A primeira entrada em `urgente` cria um alerta `pendente` na mesma transação da mudança de prioridade.
O `pg_net` avisa o ai-service depois do commit, com `POST /alerta`, corpo `{"id":"<alerta_id>"}` e cabeçalho `X-Webhook-Secret`.
O banco usa `ai_service_url` e `ai_webhook_secret` do Vault.
Se o aviso falhar ou o Vault estiver sem configuração, a fila continua normal e o alerta fica pendente.
Ocorrências urgentes anteriores à migração só geram pedido se houver nova entrada em `urgente`.

## Contrato do ai-service

| RPC da `service_role` | Retorno |
| --- | --- |
| `dados_do_alerta(p_alerta_id uuid)` | JSON com `situacao`, `ocorrencia_id`, `nome_condominio`, `titulo`, `relatado_por`, `registrado_em` da ocorrência, `celulares` dos gestores ativos e vigentes e `mensagens_hoje` com a cota usada. UUID inexistente retorna nulo. O título ausente é nulo, e o relato livre fica fora dos dados. |
| `listar_alertas_parados(p_situacao text default 'pendente')` | Até 100 alertas `pendente` ou `enviando` há pelo menos 5 minutos, por estado solicitado e dos mais antigos para os mais recentes. Retorna `id`, `situacao` e `parado_desde`. |
| `registrar_alerta(p_alerta_id uuid, p_situacao text, p_detalhe text, p_mensagens integer)` | Sem retorno. Um alerta pendente pode virar `simulado` ou `falha` com zero mensagens. A partir de `enviando`, pode virar `enviado` com até a quantidade reservada ou `falha` com zero. Estados finais são preservados em chamadas repetidas. |
| `reservar_alerta(p_alerta_id uuid, p_mensagens integer, p_limite_do_dia integer)` | `ok` troca `pendente` por `enviando` e reserva a quantidade. `ocupado` indica que não há alerta pendente com o ID. `limite` já registra `falha` na mesma operação, e o registro subsequente da PR #65 é idempotente. |

A cota considera reservas em andamento e mensagens aceitas pelo Twilio, pelo dia da reserva em `America/Sao_Paulo`.
A reserva serializa a leitura e a atualização da cota global em `READ COMMITTED`, o isolamento padrão do PostgREST.
Para registros do aplicativo, o relator é quem registrou.
Nos canais do gestor, o nome vem de `relatado_por` e fica nulo se não houver pessoa vinculada ao relato.

## Atividade e recuperação

Somente o gestor ativo e vigente do condomínio pode ler os alertas, pelo RLS.
`consultar_atividade_ocorrencia` inclui o tipo `alerta_enviado` no horário do resultado, com autoria nula e `dados.mensagens`.

O serviço pode reenfileirar os pendentes retornados pela RPC de recuperação usando a mesma reserva.
Alertas parados em `enviando` ficam disponíveis para conferência com o provedor, pois o envio pode ter sido aceito antes de uma falha na gravação do resultado.
A chamada automática à RPC de recuperação fica pendente de integração no ai-service.
A cota por condomínio, por morador ou por agrupamento continua em aberto para decisão do time.
