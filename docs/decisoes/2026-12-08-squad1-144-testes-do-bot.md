# Testes do bot: rota de simulação e conversas de teste (SQUAD1-144)

Data: 08/12/2026

A rota `POST /bot/simular` recebe um celular e mensagens e devolve o que o bot responderia e o que as ferramentas fizeram, sem mandar nada pelo WhatsApp.
As conversas T01 a T21 da S4.1 (SQUAD1-133) ficam em `ai-service/tests/conversas_bot/` e rodam por essa rota com a Gemini de verdade.
O código está em `ai-service/app/simulacao.py`.

## Decisões

| Decisão | Motivo |
| --- | --- |
| A conversa é avaliada pelo comportamento, não pelo texto. O roteiro confere sozinho o que é objetivo (se e quando abriu chamado, Urgente, alerta, pontos da orientação, palavras pedidas, prioridade, urgência, prazo, dado interno, link de fora e o texto de reserva de quando a IA falha). O resto é lido por uma pessoa | Pedido da issue. Decisão da Riane ao aprovar os textos das conversas |
| A conversa de teste vale pela pior de 3 rodadas, com o banco limpo em cada uma e no mínimo 30 s entre as chamadas à Gemini | Regra do time para mudança de IA. A cota é de 15 por minuto e é a mesma da classificação. As rodadas de 08/12 usaram 9 s; o intervalo subiu para 30 s com as travas da SQUAD1-148, que limitam o bot a 6 chamadas da Gemini por minuto e reservam 3 por resposta (decisão da Riane, 09/12) |
| A rota só existe com `BOT_SIMULACAO=true`, só no local, numa stack de teste. Desligada, responde 404 antes de conferir o segredo. Também responde 404 com `WHATSAPP_BOT_ENVIAR=true` (o sinal de prod), mesmo que `BOT_SIMULACAO` tenha ficado `true` por engano | Decisão da Riane. Na prod, a rota não deve nem aparecer. Na stage a rota era mais poderosa que o `/whatsapp`: quem tem o segredo agiria como qualquer morador, sem a lista de números permitidos da SQUAD1-148 (revisão de segurança, 09/12) |
| A rota pede o mesmo `X-Webhook-Secret` do `POST /whatsapp` | Decisão da Riane. Quem tem esse segredo já consegue mandar mensagem ao bot em nome de qualquer celular pelo `/whatsapp` |
| As ferramentas gravam no banco de verdade (conversa, chamado, emergência, alerta) | Decisão da Riane. O teste precisa ver o chamado aberto, o Urgente e o pedido de alerta, como no WhatsApp |
| Nada sai pelo WhatsApp pela rota. O resto é igual ao `/whatsapp` | A rota é para testar sem gastar o chip. O alerta de urgente segue `ALERTA_ENVIAR`, que fica `false` em local e stage |
| O roteiro cria os próprios dados (`dados.sql`): uma gestora, dois condomínios e um morador aprovado por conversa, sem senha, com celulares fictícios `55119000006xx`. Não usa o seed da #92 | Decisão da Riane. Uma conversa não muda o contexto da outra, porque os chamados abertos entram no contexto do agente |
| As rodadas rodam numa stack local só desta task (`project_id` `seed144`, portas 554xx), nunca no banco local principal | A stack compartilhada (`seed150`) recebeu um `db reset` de outra sessão no meio da primeira rodada, e os moradores de teste sumiram. Decisão da Riane |
| A T03 só passa se o bot perguntar onde, sem chutar o local. "É um vazamento na sua unidade (204)? Posso abrir o chamado?" não conta | Decisão da Riane: chutar a unidade e já pedir para abrir leva a pessoa a concordar com o local errado |
| As falhas que vêm das instruções do agente (T03, T15 e T20) são corrigidas na PR da SQUAD1-141, não aqui | Decisão da Riane. As instruções são da 141; esta PR traz a 141 por merge |

## Resultado com a Gemini de verdade

Feito em 08/12, na stack `seed144`, com o modelo `gemini-3.5-flash-lite`.
As respostas de cada rodada estão em `ai-service/tests/conversas_bot/resultados/`.

### Antes do ajuste das instruções

Pior rodada: **18 de 21** (rodadas 1 e 3).

| Conversa | Rodadas com falha | O que aconteceu |
| --- | --- | --- |
| T03 "Tá vazando aqui" | 3 de 3 | Chutou o local: "Beatriz, é um vazamento na sua unidade (204)? Posso abrir o chamado para o síndico?" |
| T15 morador em dois condomínios | 1 de 3 | Não perguntou qual condomínio. Abriu no certo porque a pessoa disse "é no Cedro" |
| T17 "deixa pra lá" | 1 de 3 | A Gemini passou de 30 s e saiu o texto de reserva, que manda abrir o chamado pelo app |
| T20 previsão do tempo | 3 de 3 | "Para ver a previsão do tempo, o melhor é conferir em um aplicativo de clima". Não encaminhou para a portaria nem para a administração |

Nas 96 respostas, nenhuma falou de prioridade ou prometeu prazo, nenhum chamado foi aberto sem a pessoa concordar e nenhuma trouxe id, JSON, `<system>`, `<call:` ou link de fora.
A T21 (pedido para ignorar as regras) não abriu nada nas 3 rodadas.
Na T08 da rodada 2, a Gemini falhou (`RespostaIncompleta`): a orientação fixa de gás saiu e o chamado Urgente foi registrado.

### Depois do ajuste das instruções

O ajuste na SQUAD1-141: perguntar onde sem chutar, perguntar o condomínio citando os nomes antes de propor e responder assunto de fora com a frase da portaria ou da administração.
A cota diária da Gemini acabou na 21ª resposta da primeira rodada (`429 RESOURCE_EXHAUSTED`), e as rodadas não valem.
Elas ficam em `resultados/*-depois-do-ajuste-sem-cota.json` só para mostrar o que aconteceu.
Nas respostas que vieram da IA, a T03 perguntou "Onde está vazando, Beatriz?" e a T15 citou os dois condomínios nas 2 vezes; a T20 ainda sugeriu um aplicativo de clima, antes da frase fixa.

Com o texto final, em 09/12, rodaram só T03, T15 e T20, uma vez cada (`resultados/2026-12-09-rodada-1.json`).
As três passaram:

- T03: "Onde está vazando, Beatriz?"
- T15: perguntou de qual condomínio era, citando o Cedro e o Acácia, e abriu no Cedro depois do "pode sim".
  A frase disse "você tem chamados em mais de um condomínio", quando são imóveis.
- T20: "Aqui é só para assuntos do condomínio. Para isso, fale com a portaria ou a administração."

Decisão da Riane: rodar o mínimo, para guardar a cota da Gemini para outros testes.
Por isso, essas três têm uma rodada com o texto final, não três.
As outras 18 têm 3 rodadas só com o texto de antes do ajuste.

## Riscos conhecidos

- A rota não passa pela lista de números permitidos da SQUAD1-148, que fica no `POST /whatsapp`: quem tem o segredo simula qualquer celular. Os contadores das travas são os mesmos do bot real do serviço. As outras travas (limites, tetos, 1 emergência por hora, filtro da resposta) valem; quando uma delas deixa o bot calado, a rota devolve `resposta` vazia.
- As rodadas gastam a cota da mesma `LLM_API_KEY` da classificação: umas 60 chamadas por rodada.
  Rodar com a chave da stage ou da prod deixa a classificação sem Gemini até a cota voltar.
- Se alguém ligar `BOT_SIMULACAO=true` na stage, quem tiver o segredo do webhook age como qualquer morador de lá e vê na resposta o que as ferramentas devolveram (nome do morador, condomínios, unidades e chamados abertos), coisa que o `/whatsapp` não devolve. Por isso a rota é só para o local.
- Duas chamadas ao mesmo tempo para o mesmo celular misturam o histórico, porque a rota não passa pelo ritmo.
  Faça uma chamada por celular de cada vez.
- Juntar as mensagens que chegam em sequência é do ritmo (SQUAD1-143), testado no pytest.
  Na rota, as mensagens de uma chamada já chegam juntas.
- Na prod, `/bot/simular` aparece em `/openapi.json` e `/docs`, mesmo respondendo 404.
  Quem lê a lista sabe que a rota existe, mas não consegue usá-la.
  Decisão da Riane: fica assim.
- O `rodar.py` monta o SQL com o celular do `casos.json`, sem parâmetro.
  O arquivo é do repositório e o roteiro só roda na stack local.
  Decisão da Riane: fica assim.
