# SQUAD1-163: "digitando…" enquanto a IA responde

Data: 09/12/2026. Decisões da Riane.

## Problema

Entre a mensagem do morador e a resposta passavam de 15 a 20 segundos sem nenhum sinal: uns 4 segundos de espera pelos pedaços da mensagem e de 8 a 12 segundos por chamada da Gemini, com 2 chamadas quando o bot usa uma ferramenta.

## Decisões

| Decisão | Por quê |
| --- | --- |
| O "digitando…" aparece **depois da espera** de `WHATSAPP_ESPERA_SEGUNDOS`, quando a IA começa a responder | Escolha da Riane: enquanto a pessoa ainda escreve, o bot não aparece digitando junto |
| Vai pela Evolution, `POST /chat/sendPresence/<instância>` com `presence: composing` e o tempo em milissegundos | Não é mensagem: não gasta cota da Gemini e não entra na fila de 3 segundos entre envios do chip |
| É renovado em blocos de 8 segundos até a resposta ficar pronta, por no máximo 8 blocos (64 segundos) | Na Evolution 2.3.7, o pedido segura pelo tempo pedido e depois tira o "digitando…" sozinho. Em blocos curtos, quando uma trava cala o bot ele some em até 8 segundos e nunca fica pendurado |
| Fora da prod (`WHATSAPP_BOT_ENVIAR` falso) não há "digitando…" | Mesma regra da resposta, que fica só no log |
| Se a Evolution recusar o "digitando…", o bot para de tentar naquela resposta e a resposta sai do mesmo jeito | O "digitando…" é um aviso, não pode atrasar nem calar a resposta |
| O log de cada resposta traz o tempo da Gemini e quantas chamadas ela fez (ou "? (falhou)") e o tempo total depois da espera, sem o texto nem o número | Absorvido da SQUAD1-165, cancelada (decisão da Riane, 09/12) |

## Testes

| Teste | Resultado |
| --- | --- |
| `test_ritmo.py` | Não aparece durante a espera; começa junto com a IA; é renovado até a resposta e para depois dela; para quando a trava cala o bot; não passa do máximo; não aparece fora da prod; falha não impede a resposta; log com o tempo e sem o número |
| `test_alerta.py` | Pedido certo para a Evolution (endereço, `apikey`, só os dígitos, `delay` em milissegundos); sem chave nem tenta; recusa vira erro HTTP |
| `test_bot_agente.py` | Log com o tempo da IA e as chamadas, sem o texto nem o número, também na falha |
| Celular de verdade (09/12, Evolution 2.3.7 do PC, número de teste da Riane) | Pelo caminho do ritmo, com a IA demorando 22 s e sem resposta no fim: o "digitando…" apareceu e sumiu sozinho depois. Nenhuma mensagem enviada |

## Riscos conhecidos

- Depois da resposta, o bloco em andamento termina sozinho na Evolution em até 8 segundos. A mensagem que chega costuma tirar o "digitando…" na hora.
- Cada bloco faz a Evolution conferir se o número tem WhatsApp, uma consulta a mais por bloco.
