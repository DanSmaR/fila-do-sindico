# SQUAD1-170: o bot não completa o local com o bloco do cadastro

Data: 09/12/2026. Decisões da Riane.

## Problema

No teste de 09/12 (23:27), o morador escreveu "Elevador parado" e, perguntado sobre bloco e andar, respondeu só "Segundo andar".
O bot propôs "elevador parado no 2º andar do bloco A".
O bloco A não foi dito: veio do cadastro do morador (apartamento no bloco A), e o condomínio tem os blocos A e B.

## Decisões

| Decisão | Por quê |
| --- | --- |
| Corrigir no prompt e com trava no código | Escolha da Riane. A regra só no prompt pode falhar de novo |
| Prompt: o bloco e a unidade do cadastro só valem para problema dentro da unidade da pessoa ("no meu apartamento"). Em área comum, o local é só o que ela disse; se o bloco fizer falta, o bot pergunta | O prompt dizia que "unidade já vem do cadastro", e a IA usou isso para completar um problema de área comum |
| Trava em `propor_chamado`: rascunho com um bloco que a pessoa não disse é recusado, e o bot pergunta em qual bloco ou propõe só com o que ela disse | Mesmo padrão das travas da SQUAD1-161: a ferramenta não guarda o que está errado |
| Contam como ditos: "bloco X", "bl X" ou "torre X" em qualquer mensagem; X sozinho numa resposta curta ("B", "no B"); e o bloco da unidade da pessoa quando ela fala da própria unidade ("meu apartamento", "minha cozinha", "aqui em casa") | Cobre as respostas comuns sem deixar passar o bloco do cadastro em área comum |

## Testes

| Teste | Resultado |
| --- | --- |
| `test_bot_agente.py` | Casos de `blocos_nao_ditos` (o caso de 09/12, bloco dito, resposta curta, torre, própria unidade); rascunho com o bloco do cadastro recusado; bloco dito pela pessoa passa; regra no prompt |
| Gemini de verdade, 09/12, com o Carlos do seed (bloco A, condomínio com A e B) | "Elevador parado" → "Em qual bloco fica o elevador?"; "Segundo andar" → propôs "Elevador do segundo andar", sem bloco; "B" → propôs "Elevador do segundo andar, bloco B". A trava não precisou agir |

## Riscos conhecidos

- Em condomínio de um bloco só, a IA pode perguntar o bloco, ou ter o rascunho recusado se completar com ele. É uma pergunta a mais, sem local errado.
- A trava olha só o bloco. Andar ou unidade inventados ainda dependem do prompt.
