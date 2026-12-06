# Recebimento de mensagens do WhatsApp pela Evolution API (`SQUAD1-102`)

Data: 05/12/2026

## Decisões

| Decisão | Motivo |
| --- | --- |
| Troca da Twilio pela Evolution API na rota `POST /whatsapp` (conforme `SQUAD1-146`) | A conta trial da Twilio exigia modelos prontos (`erro 21654`), enquanto o bot da S4.1 e os alertas da S3.3 usam texto livre pela Evolution API |
| Autenticação por `X-Webhook-Secret` validado em tempo constante contra `EVOLUTION_WEBHOOK_SECRET` | Substitui a assinatura da Twilio pelo mesmo padrão de segredo compartilhado do `POST /webhook` e impede chamadas forjadas (`401`) |
| Resposta síncrona `202 Accepted` vazia, ignorando eventos fora de `messages.upsert`, `fromMe: true` e grupos (`@g.us` / `@broadcast`) | Responde ao webhook da Evolution na hora, evita loop com mensagens do próprio chip e ignora conversas de grupo |
| Extração do remetente tratando `@s.whatsapp.net` (com opcional sufixo `:dispositivo`) e formato novo `@lid` via `remoteJidAlt` / `senderPn` | Números de `@lid` não são telefones reais; exigir o JID de telefone real evita confundir identificador interno com celular de morador |
| Normalização `+55` + DDD + `9` + 8 dígitos preservando DDD `55` e log apenas com celular mascarado (`+55119****8888`), tamanho do texto e mídia | Mantém compatibilidade com `S3.1`/`S3.3` e evita expor telefone completo, `pushName` ou relato nos logs do Render |
