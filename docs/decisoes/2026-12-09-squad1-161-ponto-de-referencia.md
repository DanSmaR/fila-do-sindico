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
| A regra fica só nas instruções do agente, sem trava no código | Escolha da Riane depois do teste com a Gemini (ver "Riscos conhecidos") |

## Testes

| Teste | Resultado |
| --- | --- |
| `test_instrucoes_pedem_ponto_de_referencia_em_area_grande` | A regra vai nas instruções do agente |
| Gemini de verdade, 09/12, 1 rodada | "vazamento na garagem" pediu o subsolo e a vaga; depois de "não sei", propôs com "Garagem" sem insistir; "perto da vaga 12" não pediu nada; "fumaça na garagem" teve a orientação e o registro de emergência |
| Gemini de verdade, 09/12, depois de tirar o subsolo da pergunta (1 chamada) | "vazamento na garagem" teve "Perto de qual vaga, mais ou menos?", e desta vez sem montar o rascunho |

## Riscos conhecidos

- Na resposta em que pede a referência, a Gemini às vezes já monta o rascunho do chamado só com a área ("Garagem"), mesmo com a instrução dizendo para não montar.
  Se a pessoa responder com a referência, o rascunho é refeito com ela.
  O chamado só abriria sem a referência se a pessoa respondesse "pode" à pergunta do subsolo.
  A Riane aceitou esse risco em 09/12; travar no código fica como melhoria futura.
