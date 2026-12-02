# Juntar ocorrências do mesmo problema (SQUAD1-127)

Data: 02/12/2026

## Produto e acesso

| Decisão | Motivo |
| --- | --- |
| Só o gestor ativo do condomínio junta e tira do grupo, e só ocorrências do mesmo condomínio | História SQUAD1-124 |
| Não se junta ocorrência concluída | História SQUAD1-124 |
| A principal é a mais avançada (Delegado, Em andamento, Novo) e, no empate, a mais antiga | História SQUAD1-124: quem já está cuidando continua cuidando |
| Sem grupo dentro de grupo: juntar com um grupo acrescenta ao mesmo grupo | Decisão da Riane |
| Os relatos seguem a principal em toda mudança de status, e a fila do gestor mostra só a principal | Decisão da Riane |
| O morador continua vendo a própria ocorrência, com o status do grupo | Decisão da Riane |
| A principal fica com a prioridade mais alta do grupo | Decisão da Riane |
| Os relatos mostram o comentário de conclusão da principal | Decisão da Riane. O comentário fica na delegação da principal; a janela da ocorrência (SQUAD1-129) busca por `ocorrencias_agrupadas` |
| Casos parecidos e sugestão de funcionário valem só para a principal | Decisão da Riane |
| O alerta de urgente só dispara se a principal ainda não tinha sido alertada | Decisão da Riane. O alerta ainda não existe na `develop`: a regra entra junto com ele |
| Tirar do grupo devolve o relato para Novo, sem responsável | História SQUAD1-124 |
| Não se tira relato de grupo concluído | Decisão da Riane |

## Técnica

| Decisão | Motivo |
| --- | --- |
| Os grupos ficam numa tabela própria (`ocorrencias_agrupadas`), uma linha por relato, e não numa coluna nova em `ocorrencias` | `ocorrencias` é liberada por coluna e já é mexida por várias PRs; a tabela nova tem RLS próprio e só o gestor lê |
| Os relatos seguem a principal por gatilho, sem reescrever `alterar_status_ocorrencia`, `delegar_ocorrencia` e `concluir_tarefa` | Vale para qualquer caminho, inclusive o link do funcionário, e não conflita com as PRs que mexem nessas funções |
| Mudar o status ou delegar um relato direto é recusado por gatilho | O status do relato só muda junto com a principal |
| A prioridade mais alta vai para a principal como decisão do gestor que juntou (`decisoes`, `definir_prioridade`) | Fica registrado quem mudou, e a IA não baixa a prioridade depois |
| `eventos_grupo` é só de inserção, como `historico_status` | Registro de quem juntou e quem tirou, para a atividade da ocorrência (SQUAD1-112) |
| A `service_role` também não lê nem escreve `ocorrencias_agrupadas` e `eventos_grupo` | Nenhum serviço precisa dos grupos hoje; o ai-service ganha leitura quando uma história pedir |
