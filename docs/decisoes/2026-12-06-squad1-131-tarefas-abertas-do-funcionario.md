# Tarefas abertas do funcionário (SQUAD1-131)

Data: 06/12/2026

## Produto e acesso

| Decisão | Motivo |
| --- | --- |
| O link de uma tarefa dá acesso à lista quando a tarefa está ativa ou foi encerrada com o funcionário (concluída por ele, ou pelo gestor enquanto estava com ele). O link revogado (a tarefa foi tirada dele) não dá acesso, nem depois que outra pessoa concluir a ocorrência, e a tela dele continua só com o aviso de hoje | Decisão da Riane: a regra 8 fala das tarefas do funcionário, e a revogada não é mais dele. O caso "outra pessoa concluiu depois" veio do revisor-rls |
| O link de tarefa encerrada dá acesso à lista por 30 dias depois da conclusão. Depois disso, o aviso não aparece e a lista fica vazia | Decisão da Riane, a partir do revisor-rls: sem prazo, um link antigo, encaminhado ou num celular trocado, veria e concluiria as tarefas do funcionário para sempre, e o síndico só cortaria desativando o funcionário |
| Funcionário desativado: a lista mostra "Acesso encerrado" e o aviso "Você tem mais N tarefas abertas" não aparece. A página da tarefa ativa dele continua funcionando | Decisão da Riane para a regra 9. Mantém a decisão do [Link de delegação](2026-11-23-link-de-delegacao-us-3.md): desativar não mexe no link de uma tarefa já delegada |
| Tarefa que a IA ainda não classificou fica no fim da lista, com "Aguardando triagem". Entre elas, a mais antiga primeiro | Decisão da Riane: o mesmo nome que o síndico vê no quadro (regra 7) |
| Sem título curto, a lista mostra o relato, cortado em duas linhas | O relato já aparece na página da tarefa (regra 11). O título curto só existe depois que a IA classifica |
| A página da tarefa mostra o título curto no lugar de "Tarefa" e a prioridade logo abaixo do condomínio | Regra 7 e o wireframe da história |
| A lista não diferencia "sem tarefas abertas" de link sem acesso: as duas mostram "Você não tem tarefas abertas." | O aviso só leva à lista quando há outras tarefas. Não revela nada sobre o link |

## Técnica

| Decisão | Motivo |
| --- | --- |
| As outras tarefas abrem pelo id da delegação, sempre junto com o token do link (`/tarefa/<token>/abertas/<id>`). A função confere que a delegação é do mesmo funcionário ativo e do mesmo condomínio do link | O banco guarda só o hash dos tokens (SQUAD1-73), então não dá para montar o link das outras tarefas. A história pede sem token novo |
| Funções novas: `tarefas_abertas_do_link`, `ver_tarefa_do_link`, `concluir_tarefa_da_lista` e `casos_parecidos_da_tarefa_da_lista`. As da SQUAD1-75 e da SQUAD1-118 não mudam | Mudança pequena: a página nova usa as funções novas, e um front antigo continua funcionando |
| `concluir_tarefa_da_lista` repete os passos de `concluir_tarefa` (trava a ocorrência, confere de novo depois da espera, histórico sem autor) e já grava `comentario_compartilhavel`. Também trava o funcionário (`for share`), como a `delegar_ocorrencia`, para um `desativar_funcionario` ao mesmo tempo esperar a conclusão | A página que conclui pela lista mostra o mesmo aviso do comentário (SQUAD1-118) |
| Se o front for publicado antes da migração, a tarefa do próprio link abre pela `ver_tarefa`, sem título curto e sem prioridade | Mesmo cuidado da SQUAD1-118 com o `concluir_tarefa` de três parâmetros |
