# Ritmo do bot no WhatsApp (SQUAD1-143)

Data: 08/12/2026

| Decisão | Motivo |
| --- | --- |
| O bot espera 4 s depois da última mensagem do mesmo celular. Se chegar outra, a espera recomeça. O valor fica em `WHATSAPP_ESPERA_SEGUNDOS` | Decisão da Riane. Curto para uma mensagem única não parecer lenta, e ajustável no Render sem PR. O bot de teste da Evolution usava 6 s |
| Mensagem repetida é reconhecida pelo `id` da Evolution, guardado em memória (os últimos 1000) | Decisão da Riane. Não depende da tabela de mensagens da SQUAD1-142. Se o serviço reiniciar, a trava da mensagem antiga cobre o reenvio |
| Mensagem com mais de 2 minutos (`messageTimestamp`) é ignorada. Sem horário, ela segue | Decisão da Riane. Pega o reenvio em massa quando a Evolution reconecta |
| Mensagem sem texto (foto sem legenda, áudio, figurinha) não vai para o ritmo | A SQUAD1-102 só extrai texto e legenda. O que fazer com mídia é do agente (SQUAD1-141) |
| O envio usa a mesma trava e o mesmo intervalo do alerta de urgente (SQUAD1-115): no mínimo 3 s entre mensagens do chip, somando bot e alerta | Regra 20 da S4.1 e o limite do chip da SQUAD1-146 |
| Fora da prod, a resposta fica só no log, por uma variável própria (`WHATSAPP_BOT_ENVIAR`), e não pelo `ALERTA_ENVIAR` | Dá para testar o bot na stage com o alerta desligado, ou o contrário |
| Até o agente do bot (SQUAD1-141) existir, não há resposta: o ritmo junta as mensagens e registra no log quantas foram | A 141 só liga o agente na função `responder` do `Ritmo` |
| O log do ritmo não tem celular nem texto, só o `id` da mensagem e quantidades | Mesmo cuidado da SQUAD1-102 com dado pessoal |
