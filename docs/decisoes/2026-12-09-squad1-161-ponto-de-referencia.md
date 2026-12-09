# SQUAD1-161: ponto de referência quando o local é uma área grande

Data: 09/12/2026. Decisões da Riane.

## Problema

Quando o morador escrevia "vazamento na garagem", o bot aceitava "garagem" como local e já propunha o chamado.
Numa garagem com vários subsolos, ou numa área grande, o síndico não sabe onde ir.

## Decisões

| Decisão | Por quê |
| --- | --- |
| Quando o local é uma área grande sem referência, o bot pergunta **uma vez** por um ponto de referência: vaga, bloco, andar ou perto de quê ("Perto de qual vaga, mais ou menos?"). Não supõe como é o lugar: a pergunta não fala em subsolo, porque nem toda garagem é no subsolo | O síndico precisa saber onde ir |
| Se a pessoa não souber ou não quiser dizer, o bot propõe o chamado com o local que ela deu, sem perguntar de novo | Não irritar quem não sabe explicar |
| A IA decide pelo bom senso o que é área grande. As instruções dão exemplos: garagem, subsolo, estacionamento, jardim, área de lazer, corredor ou bloco sem o andar | Uma lista fechada deixaria de fora o que não estivesse nela |
| Local que já é preciso ("perto da vaga 12", "elevador social", "salão de festas") não pede mais nada | Não perguntar o que a pessoa já disse |
| Em emergência, a pergunta nunca vem antes da orientação | A orientação e o registro da emergência não esperam |
| Quando falta o onde, a pergunta é aberta ("Onde fica essa parede?"). O bot não sugere o lugar nem pergunta se é na unidade da pessoa | Teste da Riane no WhatsApp em 09/12: para "parede descascando", o bot perguntou se era no apartamento dela |
| O local está bom quando alguém que nunca foi ao condomínio chega direto no problema. Fachada, parede externa, muro e telhado também são amplos | No mesmo teste, "parede externa" foi aceita como local |
| A regra fica travada na ferramenta: `propor_chamado` recebe `local_amplo`. Com local amplo, o 1º rascunho é recusado e o bot só pergunta a referência; da resposta seguinte em diante, aceita o local que a pessoa der | Só com a instrução, a Gemini seguia propondo com "parede externa" e montava o rascunho junto com a pergunta. Escolha da Riane em 09/12 |
| São até 2 perguntas sobre o local. A trava recusa de novo só quando a pessoa dá um local novo que ainda é amplo ("parede" → "parede externa"); se ela repetir o mesmo local ou não souber, aceita | 2º teste da Riane no WhatsApp (09/12): a única pergunta foi gasta logo depois de "a parede está descascando", e "parede externa" passou direto. Escolha da Riane |

## Testes

| Teste | Resultado |
| --- | --- |
| `test_instrucoes_pedem_ponto_de_referencia_em_area_grande` | A regra vai nas instruções do agente |
| Gemini de verdade, 09/12, 1 rodada | "vazamento na garagem" pediu o subsolo e a vaga; depois de "não sei", propôs com "Garagem" sem insistir; "perto da vaga 12" não pediu nada; "fumaça na garagem" teve a orientação e o registro de emergência |
| Gemini de verdade, 09/12, depois de tirar o subsolo da pergunta (1 chamada) | "vazamento na garagem" teve "Perto de qual vaga, mais ou menos?", e desta vez sem montar o rascunho |
| `test_local_amplo_pede_referencia_uma_vez_antes_do_rascunho` e `test_local_amplo_nao_passa_na_mesma_resposta_da_recusa` | A trava recusa o 1º rascunho amplo, inclusive se a IA tentar de novo na mesma resposta, e aceita o da resposta seguinte |
| Gemini de verdade, 09/12, com a trava (6 chamadas) | "tem uma parede descascando" → "Em qual parede é isso?"; "parede externa" → "Em qual bloco, perto de onde fica essa parede?"; "do lado da piscina, no bloco B" → pediu a confirmação com esse local; "vazamento na garagem" → "Em qual vaga, perto de onde?", sem rascunho |
| `test_local_amplo_novo_pede_mais_uma_referencia` e `test_local_amplo_pergunta_no_maximo_duas_vezes` | "parede" → "parede externa" pergunta de novo; depois de 2 perguntas, aceita o que vier |
| Gemini de verdade, 09/12, a conversa da Riane (5 chamadas) | "Parece que a parede está descascando" → "Em qual parede fica e perto de onde?"; "Parede externa" → "Em qual bloco ou perto de qual área fica essa parede externa?"; "do lado da piscina" → pediu a confirmação com "parede externa ao lado da piscina" |

## Riscos conhecidos

- A IA decide o que é amplo ao preencher `local_amplo`. Se marcar `false` num local amplo, o rascunho passa sem a pergunta. Nos testes com a Gemini, ela marcou certo.
- O bot de teste do PC (`evolution-teste`, fora do repositório) tem a própria cópia das instruções e não recebe esta mudança.
