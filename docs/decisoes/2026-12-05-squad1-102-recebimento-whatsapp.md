# Recebimento de mensagens do WhatsApp pelo Twilio (`SQUAD1-102`)

Data: 05/12/2026

## Decisões

| Decisão | Motivo |
| --- | --- |
| Nova rota `POST /whatsapp` no `ai-service` validando `X-Twilio-Signature` com `TWILIO_AUTH_TOKEN` | Impede chamadas forjadas ao endpoint público usando o algoritmo oficial HMAC-SHA1 do Twilio e respeitando `X-Forwarded-Proto` / `X-Forwarded-Host` atrás do proxy do Render |
| Resposta síncrona `200 OK` com TwiML vazio `<Response></Response>` (`application/xml`) | Atende ao critério da `SQUAD1-102` de apenas receber e registrar sem enviar resposta automática ao morador ainda |
| Normalização do remetente no formato `+55` + DDD + `9` + 8 dígitos preservando o DDD `55` | Mantém o mesmo padrão de `S3.1` (`private.normalizar_celular_whatsapp`) e `S3.3`, tratando números que o Twilio envia com ou sem o 9º dígito |
| Registro em log apenas de `MessageSid`, celular mascarado (`+55119****8888`), tamanho do texto e quantidade de mídias | Evita expor dados pessoais (telefone completo) ou relatos livres nos logs do Render, preparando a base limpa para a `SQUAD1-133` (`S4.1`) |
