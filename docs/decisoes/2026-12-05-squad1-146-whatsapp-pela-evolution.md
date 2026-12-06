# WhatsApp pela Evolution API no lugar da Twilio (SQUAD1-146)

Data: 05/12/2026

O envio do alerta de urgente (S3.3) e o recebimento das mensagens do bot (S4.1) passam da Twilio para a Evolution API.
Esta decisão vale para as SQUAD1-102, 107, 115, 130, 133, 141, 143, 144 e 148.

## Produto e acesso

| Decisão | Motivo |
| --- | --- |
| O WhatsApp do Sindicondo usa a Evolution API, com o chip do projeto conectado pelo QR code | A conta de teste da Twilio só envia modelos prontos (erro 21654) e não cria modelos próprios (erro 20003, Content API fora da trial). O alerta e o bot usam texto livre. A conta nova da Meta foi bloqueada pela própria Meta (erro 131031) |
| Volume baixo: uma mensagem a cada 3 segundos e um limite por dia | A Evolution não é a API oficial do WhatsApp e o chip pode ser banido. O limite do dia não vem mais do sandbox: é uma proteção, e o valor final é do time |
| Não existe mais o código de entrada (join) nem a renovação de 72 horas | Qualquer número com WhatsApp recebe. Antes da banca, basta testar o número de quem apresenta |
| Número sem WhatsApp é falha registrada | A Evolution responde na hora com erro 400 e `exists: false` |
| As travas do bot ficam no código, não só no prompt | Com um canal não oficial, abuso e loop custam o chip. Lista na SQUAD1-148 |

## Técnica

| Decisão | Motivo |
| --- | --- |
| Envio: `POST /message/sendText/<instância>` com `{number, text}` e o cabeçalho `apikey`. O número vai só com dígitos: `55`, DDD e o 9º dígito | Testado em 05/12 com a Evolution v2.3.7. A Evolution acha o número com ou sem o 9º dígito |
| Recebimento: o webhook da Evolution manda JSON com o cabeçalho `X-Webhook-Secret`, no lugar da assinatura da Twilio. Mensagens do próprio chip (`fromMe`) e de grupos são ignoradas | Testado em 05/12. O remetente vem em `data.key.remoteJid` ou, no formato novo do WhatsApp (`@lid`), em `data.key.remoteJidAlt` |
| Variáveis: `EVOLUTION_URL`, `EVOLUTION_API_KEY` e `EVOLUTION_INSTANCIA` no lugar das `TWILIO_*`. Valores só no Render | Regra 6 do AGENTS.md. Configuração na SQUAD1-107 |
| Para a demo, a Evolution roda em Docker no PC da Riane, com acesso público por um túnel fixo do ngrok. Docker e túnel ligam com o Windows | O Render grátis dorme depois de 15 minutos e a Evolution precisa ficar ligada. Sem a chave, a Evolution recusa toda chamada (401). Checklist e plano B na SQUAD1-147 |
| A decisão da SQUAD1-106 ainda fala em "mensagens aceitas pelo Twilio". Leia como "aceitas pela Evolution" | A regra desta pasta é não editar o arquivo de outra issue. O código da 106 não muda: o limite do dia é um parâmetro |
| A menção à Twilio no `supabase/config.toml` fica | É o login por SMS do próprio Supabase, que o projeto não usa |
