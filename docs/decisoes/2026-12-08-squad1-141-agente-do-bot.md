# Agente do bot no WhatsApp (SQUAD1-141)

Data: 08/12/2026

O agente conversa com o morador pela Gemini, com function calling pelo Pydantic AI, e grava só pelas ferramentas da SQUAD1-142.
O código fica em `ai-service/app/bot_agente.py` e é chamado pelo ritmo da SQUAD1-143.
O ponto de partida foi o protótipo testado pelo WhatsApp em 05/12, fora do repositório.

## Produto e acesso

| Decisão | Motivo |
| --- | --- |
| A 141 faz o agente, o contexto, o histórico, as ferramentas, a confirmação em dois passos, a emergência depois da orientação e o aviso de falha. Limites por minuto e por dia, uma emergência por hora, limite de uso da IA, tamanho da mensagem, links de fora, prioridade e prazo ficam para a SQUAD1-148 | Decisão da Riane. A 148 continua livre para o time; os pontos dela estão marcados com "SQUAD1-148" no código |
| Só morador aprovado fala com a IA. Número sem cadastro recebe um texto fixo com o link `/cadastro`; cadastro pendente, um texto fixo dizendo que espera a aprovação do síndico. Em emergência, os dois recebem a orientação fixa da regra 15. Nada é aberto | Decisão da Riane na revisão de segurança. Antes era o agente para todos (regra 19), mas aí qualquer número do mundo gastaria a cota da Gemini, que é a mesma da classificação: no teste ela acabou depois de umas 30 conversas. O T09 continua passando, porque a orientação fixa tem todos os pontos |
| A conversa é gravada só de morador cadastrado (aprovado ou pendente). De número sem cadastro, nada vai para o banco | Decisão da Riane. Dado de quem nem é morador, sem prazo de retenção (LGPD), apontado na revisão da #87 |
| A resposta tira o que é interno: bloco `<system>`, linha de JSON e o contexto do cadastro | Decisão da Riane. No teste com a Gemini, para número sem cadastro, ela copiou as instruções e o contexto na resposta. É a parte "dados internos" do filtro da 148, trazida para cá |
| A emergência de morador aprovado é garantida no código: se a mensagem tem gás, fogo, incêndio, fumaça ou pessoa presa no elevador, a resposta da IA trouxe a orientação (o "193") e ela não chamou `registrar_emergencia`, o código registra depois do envio | Decisão da Riane. No teste com a Gemini, ela orientou e não registrou em 2 de 9 conversas, e numa delas disse que o síndico tinha sido avisado. A condição do "193" é decisão da Riane na revisão de segurança: sem ela, "a conta do gás veio alta" virava Urgente |
| Não é registrada outra emergência quando já há chamado aberto da mesma emergência (mesmo tipo: gás, fogo ou fumaça, elevador) | Decisão da Riane: é o mesmo caso. Evita dois Urgentes e dois alertas para a mesma situação |
| Se a IA falhar numa emergência, o bot manda uma orientação fixa com todos os pontos da regra 15 e, de morador aprovado, registra a emergência | Decisão da Riane. No teste, a Gemini respondeu 503 duas vezes, e a pessoa recebeu só "não consegui responder", sem a orientação |
| Fora de emergência, se a IA falhar, a resposta é o aviso com o link do app (morador aprovado) ou do cadastro (os outros) | Requisito não funcional da S4.1 |
| A Gemini é chamada mais uma vez quando o Google responde 500, 502, 503 ou 504. Cota (429) não é repetida | Decisão da Riane. O 503 de "muita demanda" passou na segunda tentativa no teste de 05/12 |
| Resposta da Gemini que não terminou normalmente (`finish_reason` diferente de `stop`) conta como falha da IA. O filtro também tira a linha `<call:` | No teste, em 2 de 6 respostas a "pessoa presa no elevador", a Gemini escreveu a chamada de `registrar_emergencia` como texto (`MALFORMED_FUNCTION_CALL`), com os ids do cadastro, e não registrou nada. Assim a pessoa recebe a orientação fixa e a emergência é registrada |
| As instruções pedem que o agente pergunte onde sem chutar o local, pergunte o condomínio citando os nomes antes de propor o chamado e responda assunto de fora com a frase da portaria ou da administração, sem sugerir app nem site | Decisão da Riane, depois das conversas de teste da SQUAD1-144: a T03 chutou "na sua unidade (204)?" em 3 de 3 rodadas, a T15 não perguntou o condomínio em 1 de 3 e a T20 sugeriu um aplicativo de clima em 3 de 3 |
| Foto, áudio, vídeo, documento e figurinha chegam ao agente com uma marca (`[audio sem legenda]`, `[imagem com legenda] ...`). Reação e mensagem apagada não chegam | Regra 7 da S4.1: o agente pede para a pessoa escrever. A decisão da SQUAD1-143 deixou a mídia para a 141 |

## Técnica

| Decisão | Motivo |
| --- | --- |
| Os gatilhos da emergência no código são os da regra 15, com as mesmas exceções da trava da SQUAD1-58 e da SQUAD1-88 ("fumaça de churrasco" não conta). "Choque", "rachadura" e "vazamento grave" ficam de fora | A trava da classificação é mais larga que a regra 15 |
| O rascunho do chamado guarda o número da resposta em que foi feito; `confirmar_chamado` recusa no mesmo número | Regra 9 garantida no código: a pessoa precisa ver o resumo antes |
| O histórico (até 40 mensagens) e o rascunho ficam em memória, por celular, e expiram depois de 3 horas sem mensagem. As conversas expiradas saem da memória, há no máximo 500 (sai a mais parada) e número sem cadastro não fica guardado. O corte começa sempre numa mensagem da pessoa | Não há função no banco para ler a conversa. Se o serviço reiniciar (o Render grátis dorme), a conversa recomeça |
| Depois de abrir um chamado ou registrar a emergência, a próxima mensagem começa outra conversa no banco | A conversa fica ligada à ocorrência (regra 22), como no protótipo |
| Se o envio pela Evolution falhar, a emergência é registrada mesmo assim | O síndico recebe o alerta mesmo que a orientação não tenha chegado |
| Modelo `gemini-3.5-flash-lite` (`LLM_MODELO_BOT`) e 30 s de limite por resposta (`LLM_TIMEOUT_BOT_SEGUNDOS`) | O mesmo modelo da justificativa e do protótipo. Usa a mesma `LLM_API_KEY` e a mesma cota da classificação |

## Teste com a Gemini de verdade

Feito em 08/12, numa stack local separada, com o seed.
O resultado vale pela pior rodada, como pede a S4.1.

| Conversa | Resultado |
| --- | --- |
| T01/T02: vazamento em três mensagens e depois "pode sim, obrigada" | 3 de 3: pediu a confirmação sem perguntar nada, não abriu antes e, na resposta seguinte, abriu com o número e o link |
| T08/T10: gás, fumaça e pessoa presa no elevador, morador aprovado, 3 rodadas (rodado de novo depois das correções da revisão de segurança) | 9 de 9 registradas como Urgente, 3 delas com a Gemini recusando por cota (429) e a orientação fixa no lugar. Em todas, a resposta começou pela orientação, com os pontos da regra 15, antes de qualquer pergunta. Exemplo: "Ana, saia do local imediatamente pela escada, sem usar o elevador. Se precisar, ligue para os Bombeiros no 193. O síndico já foi avisado." |
| "A conta do gás veio alta" e "acabou o gás do botijão", morador aprovado | A IA respondeu normalmente e nada foi registrado |
| T09: gás, número sem cadastro | Orientação fixa de gás e link do cadastro, sem a IA. Nada gravado |

As outras conversas da S4.1 (T03 a T21) ficam para a SQUAD1-144, que monta a rota de simulação e as conversas de teste.
No teste, a cota grátis da Gemini acabou (429) depois de umas 30 conversas: a cota é dividida com a classificação, a sugestão, o título e os embeddings.

## Riscos conhecidos (revisão de segurança, 08/12)

Ficam anotados, sem correção nesta issue. Das correções técnicas sugeridas, a Riane escolheu só a da memória:

- Duas respostas ao mesmo tempo para o mesmo celular (mensagem que chega enquanto o bot responde) podem abrir dois chamados ou duas emergências iguais.
- Se o banco recusar a emergência (morador com dois condomínios, ou id errado vindo da IA), o erro fica só no log e a pessoa já leu que o síndico foi avisado.
- A ferramenta `registrar_emergencia` não confere os gatilhos da regra 15: um morador aprovado pode pedir à IA que registre uma emergência que não é.
- Se o tempo limite estourar durante a abertura do chamado, o chamado pode ser gravado e a pessoa receber o aviso de falha.
- Quando a IA falha, a garantia do código olha só as palavras: "a conta do gás veio alta" recebe a orientação de gás e vira Urgente, se não houver chamado de gás aberto.
- O celular do cadastro não é verificado: quem tem o número de um morador aprovado fala em nome dele (vem da SQUAD1-104 e da SQUAD1-142).
- Cadastro pendente grava cada mensagem, e qualquer pessoa consegue ficar pendente. Os limites por minuto e por dia são da SQUAD1-148, que precisa entrar antes de o bot ligar na prod.
