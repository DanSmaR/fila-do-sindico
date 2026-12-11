# Limite de chamadas da IA do bot: de 6 para 12 por minuto

Data: 11/12/2026

Com o teto de 6 chamadas da Gemini por minuto (SQUAD1-148), cabiam só 2 respostas do bot no mesmo minuto, porque cada resposta reserva 3 chamadas.
No teste da stage de 11/12, o morador respondeu "Sim" 9 s depois da pergunta do bot, a resposta saiu sem a IA e o chamado não foi criado.

## Técnica

| Decisão | Motivo |
| --- | --- |
| As outras travas da SQUAD1-148 continuam iguais | Pedido só do teto de chamadas |
| O intervalo de 30 s entre chamadas da conversa de teste (SQUAD1-144) continua | O limite real é a cota grátis de 15 por minuto, dividida com a classificação, e não só o teto do bot |
| O teto passa a ser de 12 chamadas da Gemini por minuto, somando todos os números | Decisão da Riane em 11/12, para a conversa normal (pergunta, resposta e confirmação) caber no mesmo minuto |

## Riscos

- A cota grátis da Gemini é de 15 por minuto e é dividida com a classificação.
- A classificação que falha fica pendente e é refeita depois, como já acontecia.
- Com o erro 503, cada pedido pode virar 2 tentativas: o bot sozinho pode chegar a 24 tentativas por minuto, acima da cota de 15.
