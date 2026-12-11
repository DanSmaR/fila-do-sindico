# SQUAD1-167: aviso de que o chamado não foi aberto quando a pessoa não confirma

Data: 09/12/2026. Decisões da Riane.

## Problema

Quando o bot perguntava "Posso abrir o chamado…?" e a pessoa sumia, nada acontecia.
O rascunho ficava na memória por até 3 horas, e a pessoa podia achar que o chamado tinha sido aberto.

## Decisões

| Decisão | Por quê |
| --- | --- |
| O aviso vai **só quando há um rascunho esperando a confirmação** | Escolha da Riane. Conversa parada depois de "obrigada" ou de chamado aberto não recebe nada, para não parecer spam: denúncias derrubam a nota do número |
| Sai **10 minutos** depois da pergunta, se a pessoa não escrever nada nesse tempo. Qualquer mensagem nova dela cancela o aviso | Escolha da Riane. O Render grátis dorme depois de 15 minutos sem receber nada, e o relógio do bot morre junto |
| Texto fixo, sem a Gemini, **com o resumo**: "Como não tive resposta, não abri o chamado "Parede descascando". Se quiser abrir, é só me escrever de novo." | Escolha da Riane. Não gasta cota. O resumo vem do rascunho e passa pelo filtro da resposta (links de fora, prioridade e prazo) |
| Uma vez só por rascunho, e o rascunho é apagado junto | Um "pode" atrasado não abre nada por engano: o bot propõe de novo e pede a confirmação |
| O aviso só sai se o rascunho ainda for o mesmo: se a pessoa corrigiu, desistiu ou o chamado foi aberto, nada sai | Evita aviso errado ou repetido |
| Conta no teto geral de respostas da SQUAD1-148 e respeita o botão de desligar (`WHATSAPP_BOT_LIGADO`). Fora da prod, fica só no log | As mesmas regras da resposta normal |
| O aviso é gravado em `mensagens_whatsapp` como saída e entra no histórico da IA, junto da última resposta do bot | A conversa no app mostra o aviso, e a IA sabe que ele saiu |

## Testes

| Teste | Resultado |
| --- | --- |
| `test_ritmo.py` | O aviso sai depois do tempo; mensagem nova do mesmo celular cancela; mensagem de outro celular não cancela; sem aviso a mandar, nada sai; fora da prod fica no log, sem o número |
| `test_bot_agente.py` | Rascunho esperando agenda o aviso com o resumo; o rascunho some e o aviso é gravado e anotado no histórico; "pode" depois do aviso não abre; sem rascunho ou com chamado aberto não há aviso; rascunho corrigido troca o aviso; botão de desligar e teto geral; filtro de links no resumo |
| Junção com a #107 (164), a #108 (163) e a #109 (170) | 619 passam com as quatro juntas |

## Riscos conhecidos

- O aviso depende do relógio do ai-service: se ele reiniciar ou dormir nos 10 minutos, o aviso não sai. Depois de um reinício, a SQUAD1-164 também não traz o rascunho de volta, então nada abre sem nova confirmação.
- Não foi testado com a Gemini nem no celular: o aviso é texto fixo, e a parte da IA ("pode" depois do aviso) está coberta pelo teste automatizado.
