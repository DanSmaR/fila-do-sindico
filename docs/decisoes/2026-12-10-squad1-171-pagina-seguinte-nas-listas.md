# SQUAD1-171: página seguinte nas listas do front

Data: 10/12/2026. Decisões da Riane.

## Problema

As listas do front mostravam tudo de uma vez e cresciam sem fim com cadastros e ocorrências.
Além disso, o Supabase devolve no máximo 1000 linhas por consulta (`max_rows` do `supabase/config.toml`) e corta o resto sem avisar.
Passando de 1000, o quadro perdia ocorrências, e também os motivos da IA, as delegações e os grupos, sem nenhuma mensagem de erro.

## Decisões

| Decisão | Por quê |
| --- | --- |
| Ganham página seguinte o quadro do gestor, Minhas ocorrências, Cadastros pendentes e Funcionários | São as listas que crescem com o uso. Condomínios e a atividade de cada ocorrência ficam como estão |
| Navegação com "Anterior" e "Próxima" e o aviso "Página X de Y". Com uma página só, os botões não aparecem | Escolha da Riane |
| 10 itens por página | Escolha da Riane. Começou com 20 e mudou para 10 no mesmo dia |
| No quadro, cada coluna tem a própria paginação. Passar a página do Concluído não mexe no Novo | Escolha da Riane. O contador da coluna continua mostrando o total |
| O front lê tudo em blocos de 1000 (`lerTudo`, em `web/src/lib/paginacao.ts`) e mostra 10 por vez. Filtros e ordem continuam no front. Sem migração | Escolha da Riane. Resolve o corte de 1000 sem mudar o banco a um dia da entrega. Fica mais lento só com muitos milhares de linhas |
| Toda consulta lida em blocos tem uma ordem estável (`.order('id')` ou a chave da tabela) | Sem ordem fixa, uma linha pode cair em dois blocos ou em nenhum |
| Trocar o filtro (condomínio ou prioridade) volta para a página 1 | A página antiga pode não existir na lista filtrada |
| Se a lista encolhe (um card muda de coluna, um cadastro é aprovado), a tela fica na última página que ainda existe | Não mostrar página vazia |
| Depois de agrupar, a coluna do grupo abre na página em que ele ficou | O card do grupo continua aparecendo em destaque |
| Em Cadastros pendentes, "Selecionar todos" marca só os da página aberta. Com mais de uma página, o texto vira "Selecionar todos desta página". O que já foi marcado em outra página continua marcado | Escolha da Riane: o gestor não aprova sem querer um cadastro que não viu |
| Ao registrar uma ocorrência, Minhas ocorrências volta para a página 1 | A ocorrência nova entra no topo |
| A descrição da ocorrência no app do morador passa a ter **pelo menos 20 caracteres**, sem contar os espaços das pontas. O formulário avisa antes de enviar, e `registrar_ocorrencia` recusa no banco (migração `20261210194932_descricao_minima_da_ocorrencia.sql`) | Pedido da Riane no mesmo dia, junto desta issue. Front e banco, para ninguém passar por fora |
| O mínimo vale só para o app do morador. O registro pelo gestor e o bot do WhatsApp seguem como estavam, e as ocorrências antigas curtas não mudam | Escolha da Riane. No bot, quem escreve a descrição é a IA |

## Testes

| Teste | Resultado |
| --- | --- |
| `web/src/lib/paginacao.test.ts` | 10 por página, última página, lista que encolheu, página do item, leitura que passa de 1000 linhas, erro no meio da leitura |
| Navegador (stack de teste, com 1130 ocorrências a mais, 1130 motivos da IA, 25 cadastros e 25 funcionários) | O quadro mostrou 1179 ocorrências (antes parava em 1000); Concluído com 112 páginas e Novo com as dele; o 2º bloco dos motivos (linhas 1000 a 1999) foi pedido; o filtro voltou as colunas para a página 1; "Selecionar todos desta página" marcou só a página aberta, e marcar a 2ª página somou as duas (teste feito quando eram 20 por página); o morador viu 114 páginas |
| `supabase/tests/descricao_minima_test.sql` | 17 e 19 caracteres recusados; espaços nas pontas não contam; vazio mantém "Descreva o problema."; 20 aceito; o máximo de 800 continua; o gestor ainda registra descrição curta |
| Celular (390 px) | Botões e "Página X de Y" cabem numa linha no quadro e em Funcionários |
