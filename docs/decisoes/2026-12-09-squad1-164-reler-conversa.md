# SQUAD1-164: o bot relê a conversa do banco depois de um reinício

Data: 09/12/2026. Decisões da Riane.

## Problema

O histórico e o rascunho do chamado ficam só na memória do ai-service (SQUAD1-141).
Se o serviço reinicia, o bot esquece a conversa.
No teste de 09/12, o bot perguntou "Posso abrir um chamado para o vazamento na quadra?", foi reiniciado, e o "Nao" da pessoa chegou para um bot que não sabia do que se tratava.
Na nuvem, o Render grátis dorme depois de 15 minutos sem uso: quem demorar mais que isso para responder perde a conversa.

## Decisões

| Decisão | Por quê |
| --- | --- |
| Quando a conversa não está na memória, o bot lê do banco as **10 últimas mensagens**, de até 3 horas atrás, da conversa aberta e ainda sem chamado daquele celular | Escolha da Riane: as conversas não passam de 10 mensagens. As 3 horas são o mesmo prazo da memória |
| A leitura é feita uma vez por conversa, só para morador aprovado, antes de gravar as mensagens novas | Cadastro pendente não usa a IA; gravando antes, a mensagem nova entraria duas vezes |
| **O rascunho não volta**: o bot monta de novo e pede a confirmação mais uma vez | Escolha da Riane: nada abre sem a pessoa ver o resumo, e não precisa de tabela nova |
| Mensagens seguidas da mesma direção viram uma só; o histórico começa numa mensagem da pessoa e termina numa resposta do bot | O que a pessoa mandou e ficou sem resposta antes do reinício fica de fora |
| Se a leitura falhar, a conversa começa do zero, como antes | A falha do banco não pode calar o bot |
| Numa conversa retomada, as instruções avisam que o rascunho se perdeu | No teste com a Gemini, ela tentava confirmar um rascunho que não existia |
| `confirmar_chamado` só aparece para a IA quando há um rascunho de uma resposta anterior | No teste com a Gemini, as tentativas de confirmar sem rascunho estouravam as 3 chamadas da resposta (SQUAD1-148). A trava do código continua lá |
| Se a resposta diz que abriu um chamado e nenhum foi aberto (número que a IA não viu, ou "abri", "registrei", "chamado registrado" sem número), o texto vira uma confirmação fixa com o resumo do rascunho, ou o aviso de falha sem rascunho. A orientação de emergência (com o 193) nunca é trocada. A frase sem número só conta com um rascunho esperando a confirmação; número inventado conta sempre | No teste com a Gemini, depois do reinício, ela escreveu "O seu chamado é o número 15" sem abrir nada; o 15 nem existia. Escolha da Riane: travar no código nesta tarefa. A parte do rascunho veio da revisão da PR #109 (10/12): sem ela, "obrigado" → "O síndico já foi avisado." virava o aviso de falha; escolha da Riane |

## Função no banco

`bot_ler_conversa_recente(p_celular)`, só para a `service_role`.
Lê apenas a conversa aberta e sem chamado do próprio celular; conversa que virou chamado não volta.
Se o número mudou de dono, a conversa do dono anterior também não volta: ela só é lida se o morador dela ainda tem aquele celular no perfil (achado do `revisor-rls`).
As tabelas `conversas_whatsapp` e `mensagens_whatsapp` continuam fechadas para a `service_role`.

## Testes

| Teste | Resultado |
| --- | --- |
| pgTAP `bot_ler_conversa_test.sql` (17) | Só a `service_role` chama; 10 últimas na ordem; outro celular não lê; formato `whatsapp:+55...` cai na mesma conversa; número que mudou de dono não lê a conversa antiga; mensagem de 4 horas fica de fora; conversa que virou chamado, encerrada ou parada há mais de 3 horas não volta |
| ai-service (`test_bot_agente.py`, `test_bot_ferramentas.py`) | Releitura com a confirmação pedida de novo; uma leitura só; falha sem calar o bot; pendente não relê; montagem do histórico; aviso de conversa retomada; `confirmar_chamado` escondido sem rascunho visto; abertura inventada vira confirmação; a confirmação fixa passa pelo filtro de links |
| Dois celulares no banco de teste (Ana e Carlos), com reinício | Cada um releu só a própria conversa; depois do chamado do Carlos, a dele não voltou e a da Ana continuou |
| Gemini de verdade, 09/12, com reinício no meio | "parede descascando… do lado da piscina do bloco A" → pediu confirmação; reinício; "pode" → "Para confirmar: abro o chamado "Parede descascando", em Área externa, ao lado da piscina do bloco A? Responda sim para eu abrir."; "sim, pode abrir" → chamado 53 aberto |

## Riscos conhecidos

- Depois de um reinício, a pessoa confirma duas vezes. É o preço de o rascunho não voltar.
- A trava de abertura inventada olha frases comuns ("abri", "registrei", "chamado registrado", número após "chamado"). Um jeito novo de dizer pode escapar; o "sim" seguinte continua só abrindo com rascunho.
- O texto das mensagens antigas volta para a Gemini como histórico. É o mesmo texto que já ia antes do reinício.
