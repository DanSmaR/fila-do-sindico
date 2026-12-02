# Casos parecidos na página da tarefa (SQUAD1-118)

Data: 02/12/2026

## Produto e acesso

| Decisão | Motivo |
| --- | --- |
| A página da tarefa mostra "Casos parecidos já resolvidos", com até 3 comentários de conclusão. Sem caso parecido, a seção não aparece | História S3.4 (SQUAD1-98), regras 5 e 6 |
| Só o comentário: nada de link, condomínio, nome ou unidade do morador, relato, funcionário ou data | História S3.4, regra 5: a página abre sem login |
| Só aparecem comentários escritos depois desta mudança. Os antigos nunca aparecem | Decisão da Riane: eles foram escritos quando a página dizia "Só o síndico vê o comentário". Substitui, para os comentários novos, a regra de [Link de delegação](2026-11-23-link-de-delegacao-us-3.md) de que só o gestor vê o comentário |
| Os casos vêm da carteira do síndico que enviou a tarefa (`delegacoes.criado_por`), não de todos os gestores do condomínio. Se ele deixou de ser gestor do condomínio da tarefa ou do caso, o caso não aparece | Revisor-rls da SQUAD1-116: num condomínio com dois gestores, o funcionário veria casos dos condomínios que só o outro administra |
| Só com o link que vale (delegação ativa e ocorrência em Delegado). Link inválido, concluído ou revogado não mostra nada | Mesmo acesso dos dados da tarefa na `ver_tarefa` (SQUAD1-75) |
| O comentário mostrado troca e-mail, CPF, telefone e número de apartamento, unidade, casa, sala, loja ou cobertura por "[removido]". Comentário que fica sem texto útil não aparece | Decisão da Riane para o ponto "a definir" da tarefa: mesmos padrões do título curto (SQUAD1-113) |
| A limpeza é melhor esforço: nomes, endereços e unidade sem a palavra antes ("do 302") passam | Uma regex não reconhece esses casos. Quem protege é o aviso novo da tela |
| O aviso do comentário passa a ser "Conte o que você fez, sem nomes, telefones nem senhas. Isso ajuda quem pegar um caso parecido." | Decisão da Riane, a partir da sugestão da história: o comentário deixa de ser visto só pelo síndico. "Senhas" entrou pela revisão de segurança: o funcionário pode escrever a senha do portão ou o código do alarme |

## Técnica

| Decisão | Motivo |
| --- | --- |
| Coluna nova `delegacoes.comentario_compartilhavel`, falsa por padrão. Só a página nova marca, chamando `concluir_tarefa(p_token, p_comentario, p_compartilhavel)`; a versão de dois parâmetros continua igual e não marca | A página que mostra o aviso novo é quem tem o consentimento. Uma página antiga ainda aberta ("Só o síndico vê") não compartilha (revisão de segurança, no lugar de um gatilho que marcava tudo). Se o front for publicado antes da migração, ele conclui pela versão antiga, sem compartilhar |
| Função pública nova `casos_parecidos_da_tarefa(p_token)`. A `ver_tarefa` não muda | Mudar as colunas da `ver_tarefa` exigiria recriá-la; uma função separada também deixa a seção falhar sozinha |
| A função confere de novo o status `concluido`, o vínculo de quem enviou a tarefa e que o caso não é a própria ocorrência, sem depender só da busca da SQUAD1-108 | Um erro na busca não pode publicar comentários de outra carteira (revisor-rls) |
| A função é plpgsql. Antes da busca da SQUAD1-108 existir, ou se ela falhar, devolve vazio | A migração não depende da ordem de merge, e o visitante nunca vê um erro interno |
| A limpeza fica em `private.limpar_dados_pessoais`, fora da API. As quebras de linha ficam | O visitante chama só a função pública |
| No front, um erro na busca só esconde a seção; a tarefa e o botão Concluir continuam | Os casos parecidos ajudam, mas não podem atrapalhar a conclusão |
| Os 8 casos da demo da SQUAD1-109 são gravados direto como concluídos, sem passar pela `concluir_tarefa`. Depois que a 109 e a 118 estiverem na `develop`, o bloco da 109 precisa marcar `comentario_compartilhavel = true` | Senão os casos da demo não aparecem na página da tarefa |

Depende da busca `private.casos_parecidos(p_ocorrencia_id, p_gestor_id)` da SQUAD1-108, no formato descrito em `docs/decisoes/2026-12-02-squad1-116-embeddings.md` (na PR da SQUAD1-116, ainda não na `develop`).
