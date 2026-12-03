# Sugestão de funcionário no ai-service (SQUAD1-119)

Data: 02/12/2026

## Produto e acesso

| Decisão | Motivo |
| --- | --- |
| A sugestão é feita logo depois que a IA classifica a ocorrência, pelo webhook ou pelo "classificar pendentes" | Decisão da Riane: a sugestão precisa da categoria |
| Hidráulica, elétrica, estrutura e elevador: zelador ou manutenção. Segurança: porteiro ou zelador. Limpeza: auxiliar de limpeza ou zelador. Convivência e "outros": ninguém, o síndico resolve | Decisão da Riane. No elevador e no gás, quem recebe a tarefa chama a empresa responsável, como nos casos da SQUAD1-109 |
| Um profissional da área também serve: eletricista para elétrica, encanador para água e esgoto, pedreiro para reparos no prédio | Decisão da Riane: "Eletricista" funciona mesmo sendo texto livre |
| Entre os que servem, fica quem tem menos tarefas abertas (delegações ativas). No empate, o nome em ordem alfabética | A história pede a menor carga; o desempate fixo faz o resultado não mudar a cada vez |
| Vale a categoria gravada no banco. Se o gestor já escolheu outra antes da IA terminar, vale a dele | `gravar_classificacao` mantém a escolha do gestor |
| O motivo é uma frase para o síndico: nome, função, o assunto da categoria e as tarefas abertas. Sem ninguém, diz por quê | A história pede o motivo, mesmo quando ninguém é sugerido |
| Fica de fora: sugerir de novo quando o síndico muda a categoria à mão, e sugerir para ocorrências que já estavam em Novo antes desta tarefa | Decisão da Riane: se precisar, vira outra tarefa |
| Fica de fora: tentar de novo quando a sugestão falha (banco fora do ar, serviço reiniciado no meio). A ocorrência fica sem sugestão, e o "classificar pendentes" não pega, porque ela já tem prioridade | Decisão da Riane: se o time quiser a nova tentativa, vira outra tarefa |

## Técnica

| Decisão | Motivo |
| --- | --- |
| A função `dados_da_sugestao` devolve o status, a categoria e os funcionários ativos do condomínio, com as tarefas abertas. Só a `service_role` chama | O ai-service lê os funcionários só por essa função, que não devolve o celular nem o `token_hash` do link. A `service_role` continua com os privilégios padrão do Supabase nas duas tabelas: esta tarefa não muda isso |
| A Gemini compara as funções pelo sentido, com saída estruturada (os números das funções da lista). Sem chave, com erro ou demora, uma regra por palavra decide | A função é texto livre. Mesma reserva da classificação: o serviço funciona sem a Gemini |
| Usa o mesmo modelo e o mesmo tempo limite da justificativa (`LLM_MODELO_JUSTIFICATIVA`, `LLM_TIMEOUT_JUSTIFICATIVA_SEGUNDOS`) | Nenhuma variável de ambiente nova |
| A Gemini só é chamada quando há funcionário ativo e a categoria tem quem resolva. Ainda assim, cada ocorrência pode fazer uma chamada a mais, inclusive no "classificar pendentes" (até 20 por vez) | Fica de olho na cota grátis da Gemini; se faltar, a regra por palavra decide |
| Se a sugestão falhar, a classificação continua gravada e o erro fica no log | A prioridade é o mais importante para a fila |
| Fora de Novo, o ai-service nem tenta gravar | `gravar_sugestao_funcionario` recusaria (SQUAD1-110) |
