# supabase/ — banco, Auth, Storage e RLS

Siga também o `AGENTS.md` da raiz.

## Comandos

```bash
npx supabase start                    # sobe o Supabase local (precisa de Docker)
npx supabase db reset                 # recria o banco: migrações + seed.sql
npx supabase migration new <nome>     # cria supabase/migrations/<timestamp>_<nome>.sql
npx supabase stop
```

Studio local: http://127.0.0.1:54323

## Regras

- Criar ou alterar tabela: siga `.claude/skills/nova-tabela/SKILL.md`.
- `decisoes`, `historico_status` e `classificacoes_ia` são só de inserção (gatilho da SQUAD1-91).
  Uma migração que precise mesmo corrigir dados nelas desativa o gatilho só dentro dela (`alter table ... disable trigger ...` e depois `enable always trigger ...`, nunca só `enable`, que tira a proteção contra o modo `replica`) e explica o motivo.
- Tabela que o ai-service lê pela API REST precisa de `grant select ... to service_role` na migração.
  Projetos novos do Supabase não dão esse acesso por padrão (SQUAD1-94).
- Toda tabela em `public` tem `enable row level security` e políticas explícitas para cada
  operação que o front usa.
- Use `(select auth.uid())` nas políticas (avaliado uma vez por consulta, não por linha).
- Funções `security definer` sempre com `set search_path = ''` e nomes qualificados
  (`public.vinculos`), e validando quem chama.
- Nada de dados reais no `seed.sql`: só dados de teste.
- O admin não tem tela na Sprint 1: aprovações de admin são feitas pelo Studio, por um membro
  do time com login próprio. No SQL Editor, use "impersonate" com a sua conta de admin e chame
  a função (ex.: `select public.aprovar_solicitacao_condominio('<id>');`): as funções conferem
  quem chama por `auth.uid()`, então rodar como `postgres` não funciona.
- Novo admin: inclua a conta em `public.administradores_plataforma` pelo Studio. O trigger
  `administradores_definir_papel` muda `profiles.role` para `admin`.

## Modelo de dados

As migrações ficam em `supabase/migrations/`, em ordem de data.
Cada uma começa com um comentário dizendo o que faz e a issue
(`grep -m1 '^--' supabase/migrations/*.sql` lista todas).
Não liste migrações aqui: toda PR com migração mexeria no mesmo parágrafo.

| Tabela | Para quê |
| --- | --- |
| `alertas_urgentes` | Um pedido por ocorrência, com `situacao` (`pendente`, `enviando`, `enviado`, `simulado` ou `falha`), quantidade de mensagens, detalhe e horários |
| `profiles` | Perfil 1:1 com `auth.users`. `role` (`admin`, `gestor`, `morador`), `nome` e `celular` (`55` + DDD + 9 dígitos, opcional apenas em contas legadas). O usuário não altera `celular` nem `role` direto pela API |
| `administradores_plataforma` | Contas de admin, uma por pessoa do time |
| `solicitacoes_condominio` | Pedido do gestor para cadastrar um condomínio, analisado pelo admin. Não usado na Sprint 1 (o gestor cadastra direto) |
| `condominios`, `imoveis` | Cadastro permanente do condomínio e das unidades |
| `vinculos` | Quem acessa qual condomínio (`gestor`, `morador`, `funcionario`), `status` `ativo`/`encerrado`, vigência, quem aprovou e quem encerrou |
| `vinculos_imovel` | Unidades de cada vínculo (morador pode ter mais de uma) |
| `solicitacoes_vinculo` | Pré-cadastro do morador (criado pelo cadastro); o gestor do condomínio aprova ou recusa |
| `documentos_comprobatorios` | Comprovantes no bucket privado `documentos`, caminho `<uid>/<arquivo>` |
| `anexos` | Fotos do chamado no bucket privado `fotos_chamados` (SQUAD1-162), caminho `<ocorrencia_id>/<uuid>.<jpg\|png\|webp>`, até 3 por chamado e 5 MB cada. Só o bot grava, por `bot_anexar_foto`; leem o gestor do condomínio, quem registrou e o admin (o Storage segue o RLS de `anexos`) |
| `ocorrencias`, `anexos`, `classificacoes_ia`, `decisoes`, `historico_status` | Ocorrências, arquivos, sugestões da IA, decisões e mudanças de status |
| `comentarios_ocorrencia` | Comentários internos do síndico em ocorrências (`texto` até 800 caracteres, `autor_id`, `created_at`). Somente inserção (gatilho da SQUAD1-91) e escrita só por `adicionar_comentario_ocorrencia` |
| `conversas_whatsapp`, `mensagens_whatsapp` | Sessões de atendimento e mensagens do bot no WhatsApp (SQUAD1-142): histórico imutável (`mensagens_whatsapp` só inserção), visíveis apenas ao gestor ativo quando vinculadas a uma ocorrência do condomínio |
| `ocorrencias_agrupadas`, `eventos_grupo` | Grupos de ocorrências do mesmo problema (SQUAD1-127): `ocorrencias_agrupadas` tem uma linha por relato, com a `principal_id` (do mesmo condomínio, garantido por chave composta) e quem juntou; a principal não tem linha. `eventos_grupo` guarda quem juntou e quem tirou do grupo, só inserção |
| `funcionarios` | Contatos dos funcionários de cada condomínio, **sem conta nem login**, cadastrados pelo gestor para a delegação: `nome`, `celular` (só dígitos, `55` + DDD + 9 dígitos), `funcao` (texto livre), `ativo`, `criado_por`. Celular único entre os ativos do mesmo condomínio. Não usa `vinculos` |
| `delegacoes` | Ocorrências delegadas a funcionários (US 3): `ocorrencia_id`, `condominio_id`, `funcionario_id` (do mesmo condomínio, garantido por chave composta), `situacao` (`ativa`, `concluida`, `revogada`), `comentario` do funcionário (até 800, só na conclusão), `comentario_compartilhavel` (verdadeiro quando o funcionário concluiu pela página nova da tarefa, que avisa que o comentário ajuda casos parecidos; fora do grant de leitura), `criado_por` e as datas. Guarda só o hash do token (`token_hash`, SHA-256); o token puro nunca é gravado. Só uma delegação ativa por ocorrência |
| `sugestoes_funcionario` | Funcionário sugerido pela IA para a ocorrência (SQUAD1-110): `funcionario_id` (nulo quando ninguém serve) e `motivo` (até 800). Só inserção; vale a mais recente, e só se o funcionário continuar ativo |
| `decisoes_responsavel` | Cada decisão do síndico sobre quem resolve: `resultado` (`enviou_sugerido`, `trocou`, `assumiu` ou `sem_sugestao`), `sugestao_id`, `funcionario_id` (nulo em `assumiu`) e `autor_id`. Só inserção; para medir os acertos da IA, vale a primeira de cada ocorrência |
| `responsaveis_gestor` | Síndico responsável pela ocorrência ("Eu cuido"): `gestor_id`, no máximo um por ocorrência. Um gatilho apaga a linha quando o status muda para `novo` ou `delegado`; em `concluido` ela fica. O funcionário responsável continua em `delegacoes` |
| `resumos_ocorrencia` | Resumo da ocorrência escrito pela IA (SQUAD1-169): `ocorrencia_id` (chave), `condominio_id` (chave composta com a ocorrência), `texto` (até 500 caracteres), `modelo_versao`, `gerado_em`. Num grupo, fica na principal e junta todos os relatos |
| `embeddings_ocorrencia` | Vetor de 768 dimensões (`extensions.vector(768)`, `pgvector`) de cada ocorrência para busca de casos parecidos (SQUAD1-108): `ocorrencia_id`, `condominio_id`, `embedding`, `modelo`, `com_conclusao`, `updated_at`. Sem acesso direto pela API; leitura e escrita só por funções |
| `avisos_morador` | Avisos no WhatsApp ao morador quando a ocorrência é encaminhada ou concluída (`SQUAD1-130`): chave única `(ocorrencia_id, tipo)` (`encaminhada` / `concluida`), `situacao` (`pendente`, `enviando`, `enviado`, `simulado`, `falha`), `mensagens` e `dia_reserva` compartilhados na cota diária do chip; leitura só para o gestor ativo do condomínio |

Ainda não existem: `conversas` e `mensagens` (chat). A escrita de anexos existe só para o bot
(`bot_anexar_foto`, SQUAD1-162). A ocorrência é criada só pelas funções `registrar_ocorrencia` (morador) e
`registrar_ocorrencia_gestor` (descrição de até 800 caracteres), e o status muda só por
`alterar_status_ocorrencia`. O status é `novo`, `em_andamento`, `delegado` ou `concluido`;
`delegado` só vem da delegação para um funcionário (US 3), nunca da troca manual.
`ocorrencias.origem` diz o canal (`aplicativo` para a do morador;
`whatsapp`, `telefone`, `presencial` ou `vistoria` para a do gestor) e `relatado_por`, opcional,
aponta para o morador que relatou ao gestor.
Num grupo de ocorrências, só a principal muda de status: os relatos seguem a principal pelo gatilho `ocorrencias_relatos_seguem_a_principal`, com histórico.
Mudar o status ou delegar um relato é recusado.

### Acesso

- Acesso a um condomínio = vínculo `ativo` e vigente. Use `public.eh_gestor_aprovado(condominio_id)`
  nas políticas do gestor e `public.eh_admin_plataforma()` nas do admin.
- Vínculo encerrado perde o acesso na hora; a pessoa continua vendo o próprio vínculo (histórico).
  O ex-morador continua vendo as ocorrências que registrou pelo app (`origem = 'aplicativo'`);
  a ocorrência registrada pelo gestor só é vista por quem tem vínculo ativo.
  Toda função nova que grave ocorrência precisa manter isso: `origem = 'aplicativo'` só para
  ocorrência registrada por morador.
- A lista pública de condomínios (`anon`) mostra só `id` e `nome`, e só de condomínios com gestor
  ativo: o front precisa usar `.select('id, nome')`.
- O morador não vê a prioridade, o motivo da IA nem o título curto, só o status. `urgencia_atual`,
  `categoria_atual` e `titulo_curto` ficam fora da leitura direta de `ocorrencias` para todo usuário logado
  (permissão por coluna vale para o papel inteiro), e `classificacoes_ia` e `decisoes` só são
  lidas pelo gestor ativo e pelo admin. O painel do gestor lê a lista com a prioridade e o título curto pela função
  `listar_ocorrencias_gestor()`. Um `.select('*')` ou com `urgencia_atual` ou `titulo_curto` em `ocorrencias` dá erro
  de permissão.
- `ocorrencias` é liberada por coluna para `authenticated`: coluna nova que o front precise ler
  entra na migração com `grant select (coluna) on public.ocorrencias to authenticated`.
- `comentarios_ocorrencia` só é lida pelo gestor ativo do condomínio (morador, visitante e admin não leem) e só é escrita por `adicionar_comentario_ocorrencia`.
- `alertas_urgentes` só é lida pelo gestor ativo do condomínio e só é gravada pelo gatilho da ocorrência e pelas RPCs da `service_role`.
- `funcionarios` só é lida pelo gestor ativo do condomínio (morador, visitante e admin não leem) e
  só é escrita por `cadastrar_funcionario` e `desativar_funcionario`. Desativado continua na lista
  (`ativo = false`) e some da delegação; desativar não mexe em tarefas já delegadas. Edição e
  reativação ficam fora da Sprint 2: para "reativar", cadastre de novo.
- `delegacoes` só é lida pelo gestor ativo do condomínio, e nunca a coluna `token_hash`
  (morador, visitante e admin não leem). Não tem `insert`, `update` nem `delete` livres: a escrita
  é pelas funções do gestor (SQUAD1-74) e do link público (SQUAD1-75). Visitante não lê a tabela
  de jeito nenhum; a página do link usa só as funções.
- `ocorrencias_agrupadas` e `eventos_grupo` só são lidas pelo gestor ativo do condomínio (morador, visitante e admin não leem).
  A escrita é só por `juntar_ocorrencias` e `tirar_do_grupo`.
  O morador continua vendo a própria ocorrência, com o status do grupo.
- `sugestoes_funcionario`, `decisoes_responsavel` e `responsaveis_gestor` só são lidas pelo gestor ativo do condomínio (morador, visitante e admin não leem) e só são escritas por funções; nem a `service_role` acessa as tabelas direto.
  As duas primeiras são só de inserção (mesmo gatilho da SQUAD1-91), e a correção por migração segue a regra do início deste arquivo.
- Para mostrar a sugestão, o front usa só a linha mais recente de `sugestoes_funcionario` e confere se o funcionário está `ativo`.
  Se não estiver, não há sugestão: a linha anterior não volta a valer.
  No card, ela aparece só em `novo`; na janela de Delegar, sempre que ela abrir (o banco compara a escolha com a sugestão em qualquer status que permita delegar).
- `resumos_ocorrencia` só é lida pelo gestor ativo do condomínio. O morador não lê, nem da
  própria ocorrência: num grupo, o resumo junta o que os vizinhos relataram. Só a `service_role`
  (o ai-service) grava. Os gatilhos `resumo_ao_mudar_relato` (descrição ou local mudou, ex.:
  `bot_atualizar_chamado`) e `resumo_ao_mudar_grupo` (insert em `eventos_grupo`) chamam
  `POST /resumo` do ai-service pelo `pg_net`, com o segredo do Vault, no máximo 1 vez por minuto
  por ocorrência (`private.avisos_resumo`). Quem vira relato de um grupo perde o resumo próprio.
- `embeddings_ocorrencia` não tem leitura nem escrita diretas pela API (`anon`, `authenticated` e
  `service_role`). A busca `buscar_casos_parecidos` devolve até 3 ocorrências concluídas apenas da
  carteira de condomínios em que quem chama é gestor ativo.

### Cadastro (`supabase.auth.signUp`, campo `options.data`)

| Campo | Gestor | Morador |
| --- | --- | --- |
| `nome` | obrigatório | obrigatório |
| `tipo_cadastro` | `'gestor'` | `'morador'` |
| `celular` | obrigatório (normalizado em `55` + DDD + 9 dígitos) | obrigatório (normalizado e único entre moradores ativos no condomínio) |
| `condominio_id` | — | obrigatório (condomínio com gestor ativo) |
| `unidade` | — | obrigatório |

O trigger `handle_new_user` valida e normaliza os campos (incluindo o 9º dígito via `private.normalizar_celular_whatsapp`), cria o perfil com o `role` e, para morador, a
solicitação de vínculo pendente. Campo faltando ou celular de morador já ativo no mesmo condomínio = o cadastro falha com a mensagem do erro (duplicidade entre pendentes é barrada na aprovação em `aprovar_solicitacao_vinculo`).
Como o `supabase.auth.signUp()` mascara erros de trigger em uma mensagem genérica, o front consulta `celular_morador_disponivel(p_condominio_id, p_celular)` antes do `signUp` para exibir o aviso específico de celular duplicado, enquanto o `handle_new_user` segue como trava definitiva no banco.

### Regras dos campos (`SQUAD1-172`)

As mesmas do front (`web/src/lib/validacao.ts`), no gatilho `private.conferir_campos_texto()` (`security definer`, porque quem escreve não tem acesso ao schema `private`).
Ele confere só o campo que está sendo escrito ou alterado: uma linha antiga fora da regra continua podendo ser aprovada, desativada ou mudar de status.
Nos campos curtos (nomes, unidade, bloco e local), tira os espaços das pontas e junta os repetidos antes de gravar.
Erro de regra: código `23514`, com a mensagem em português.
Na aprovação, `aprovar_solicitacao_condominio` e `aprovar_solicitacao_vinculo` ligam `fila.copiando_pedido` na transação: o condomínio e a unidade de um pedido antigo são copiados como estavam, mesmo fora das regras.

| Campo | Regra |
| --- | --- |
| `condominios.cnpj` e `solicitacoes_condominio.cnpj` | Com letras e números, como a Receita emite desde julho de 2026: 12 caracteres de `0-9` ou `A-Z` e 2 dígitos verificadores certos (`private.cnpj_valido`). `cadastrar_condominio` limpa a pontuação e passa para maiúscula |
| `condominios.nome` e `solicitacoes_condominio.nome_condominio` | De 2 a 120 caracteres |
| `imoveis.bloco`, `imoveis.unidade`, `solicitacoes_vinculo.bloco_solicitado` e `unidade_solicitada` | Até 20 caracteres |
| `motivo_recusa` (as duas solicitações) e `vinculos.motivo_encerramento` | Até 800 caracteres |
| `ocorrencias.local` | Até 200 caracteres |
| `profiles.nome` e `funcionarios.nome` | Letras (com acento), separadas por um espaço, apóstrofo ou hífen, de 2 a 100 caracteres (`private.nome_de_pessoa_valido`) |

### Funções chamadas pelo front (`supabase.rpc`)

Em ordem alfabética: a função nova entra no lugar dela, não no fim.

| Função | Quem pode |
| --- | --- |
| `adicionar_comentario_ocorrencia(p_ocorrencia_id, p_texto)` | gestor ativo do condomínio. Grava comentário interno (até 800 caracteres, não aceita texto vazio nem só espaços) em qualquer ocorrência do condomínio e devolve o `id` |
| `alterar_status_ocorrencia(p_ocorrencia_id, p_status)` | gestor ativo do condomínio. Muda só o status (`novo`, `em_andamento`, `concluido`; não aceita `delegado`, mas tira a ocorrência de `delegado`), preenche ou limpa `concluido_em`, grava em `historico_status` e **revoga a delegação ativa** ("assumir de volta") |
| `aprovar_solicitacao_condominio(p_solicitacao_id)` | admin. Para depois da Sprint 1, quando o cadastro passar pela análise do admin |
| `aprovar_solicitacao_vinculo(p_solicitacao_id)` | gestor ativo do condomínio |
| `assumir_ocorrencia(p_ocorrencia_id)` | gestor ativo do condomínio ("Eu cuido"). Não vale para ocorrência concluída. Muda o status para `em_andamento` (com histórico), revoga a delegação ativa, grava quem chama em `responsaveis_gestor` e registra `assumiu` em `decisoes_responsavel`. Repetir com o mesmo gestor não muda nada |
| `buscar_casos_parecidos(p_ocorrencia_id)` | gestor ativo do condomínio da ocorrência. Devolve até 3 ocorrências concluídas parecidas (semelhança cosseno `>= 0.88`, qualquer prioridade) apenas da carteira de condomínios do gestor autenticado: `ocorrencia_id`, `condominio_id`, `condominio_nome`, `titulo_curto`, `local`, `descricao`, `concluido_em`, `comentario_conclusao`, `semelhanca`. Sem caso parecido ou fora da carteira, devolve lista vazia |
| `cadastrar_condominio(p_nome, p_cnpj)` | gestor. **Sprint 1:** cria o condomínio e o vínculo de gestor já ativo; CNPJ com 14 caracteres (letras e números, dígitos verificadores certos), único |
| `cadastrar_funcionario(p_condominio_id, p_nome, p_celular, p_funcao)` | gestor ativo do condomínio. Devolve o `id`. `p_celular` só com dígitos (`5511999998888`; o front converte a máscara); nome até 120 e função até 60 caracteres (a função tira os espaços das pontas). Recusa celular já usado por um funcionário ativo do mesmo condomínio |
| `casos_parecidos_da_tarefa(p_token)` | quem tem o link (`anon` ou `authenticated`). Só com o link ativo: até 3 linhas com uma coluna, `comentario`, o comentário de conclusão de cada caso parecido da carteira do síndico que enviou a tarefa. Só comentários com `comentario_compartilhavel` (escritos depois da SQUAD1-118), com e-mail, CPF, telefone e número de unidade trocados por `[removido]` (`private.limpar_dados_pessoais`, melhor esforço). Nada de link, condomínio, morador, relato ou funcionário. Antes da busca da SQUAD1-108 existir, ou se ela falhar, lista vazia (SQUAD1-118) |
| `casos_parecidos_da_tarefa_da_lista(p_token, p_delegacao_id)` | quem tem o link (`anon` ou `authenticated`). Como `casos_parecidos_da_tarefa`, para uma tarefa escolhida na lista de tarefas abertas: a delegação precisa ser do mesmo funcionário ativo e do mesmo condomínio do link (SQUAD1-131) |
| `celular_morador_disponivel(p_condominio_id, p_celular)` | visitante ou usuário logado (`anon` ou `authenticated`). Aceita condomínio aberto a cadastro e celular nos mesmos formatos do `handle_new_user()`; devolve `true` se o número não estiver em uso por morador ativo naquele condomínio, ou `false` caso contrário. Usada antes do `signUp` porque o Supabase Auth mascara erros de trigger; a trava definitiva continua no banco |
| `classificar_pendentes()` | gestor com vínculo ativo em algum condomínio. Chamada pelo painel ao abrir, sem esperar a resposta. Se houver ocorrência sem prioridade criada há mais de 2 minutos, pede ao ai-service (`POST /classificar-pendentes`, pelo `pg_net`) que classifique até 20 delas. Também chama quando falta embedding (SQUAD1-116, só depois que a `ocorrencias_sem_embedding` da SQUAD1-108 existir); o ai-service gera até 20. Sem pendência, não chama nada. No máximo um pedido por minuto, somando todos os gestores (`private.classificar_pendentes_controle`). Não devolve dado nenhum |
| `concluir_tarefa(p_token, p_comentario)` | quem tem o link (`anon` ou `authenticated`). Exige delegação ativa e ocorrência `delegado`, trava a ocorrência antes de revalidar o token, limita comentário a 800 caracteres (só espaços vira nulo), conclui ocorrência e delegação e grava histórico com `autor_id` nulo. Link que não vale mais: "Esta tarefa já foi encerrada." ou "Esta tarefa não está mais atribuída a você." |
| `concluir_tarefa(p_token, p_comentario, p_compartilhavel)` | quem tem o link (`anon` ou `authenticated`). Igual à de dois parâmetros, e grava `comentario_compartilhavel` quando `p_compartilhavel` é verdadeiro e há comentário. Só a página nova da tarefa usa, porque ela mostra o aviso de que o comentário ajuda casos parecidos (SQUAD1-118) |
| `concluir_tarefa_da_lista(p_token, p_delegacao_id, p_comentario, p_compartilhavel)` | quem tem o link (`anon` ou `authenticated`). Conclui uma tarefa escolhida na lista de tarefas abertas, com as mesmas regras e mensagens de `concluir_tarefa`. A delegação precisa ser do mesmo funcionário ativo e do mesmo condomínio do link (SQUAD1-131) |
| `definir_prioridade_ocorrencia(p_ocorrencia_id, p_urgencia, p_justificativa)` | gestor ativo do condomínio. Confirma ou muda a prioridade (`urgente`, `alta`, `normal` ou `baixa`); `p_justificativa` é opcional. Grava em `decisoes` (`acao = 'definir_prioridade'`) e atualiza `urgencia_atual`. Depois disso, a IA não muda mais a urgência. Não vale para ocorrência concluída |
| `consultar_atividade_ocorrencia(p_ocorrencia_id)` | gestor ativo e vigente do condomínio. Devolve a atividade em ordem cronológica. Veja o [contrato da SQUAD1-112](../docs/decisoes/2026-12-03-squad1-112-consulta-da-atividade.md). |
| `delegar_ocorrencia(p_ocorrencia_id, p_funcionario_id)` | gestor ativo do condomínio. O funcionário precisa estar ativo e ser do mesmo condomínio; a ocorrência não pode estar concluída. Revoga a delegação anterior (trocar o responsável é delegar de novo), cria a nova, muda o status para `delegado` (com histórico), registra em `decisoes_responsavel` se seguiu a sugestão (o banco compara; o front não informa) e **devolve o token do link uma vez** (43 caracteres, base64url); o banco guarda só o hash |
| `desativar_funcionario(p_funcionario_id)` | gestor ativo do condomínio do funcionário. Marca `ativo = false`; repetir não muda nada |
| `encerrar_vinculo(p_vinculo_id, p_motivo)` | vínculo de gestor: admin; de morador ou funcionário: gestor do condomínio ou admin |
| `juntar_ocorrencias(p_ocorrencia_ids)` | gestor ativo do condomínio. Junta de 2 a 50 ocorrências não concluídas do mesmo condomínio e devolve o `id` da principal: a mais avançada (`delegado`, `em_andamento`, `novo`) e, no empate, a mais antiga. Um relato conta como a principal do grupo dele (sem grupo dentro de grupo). Os relatos ficam com o status da principal, a delegação ativa de um relato é revogada e a principal fica com a prioridade mais alta do grupo (gravada em `decisoes`) |
| `listar_ocorrencias_gestor()` | qualquer usuário logado; devolve só as ocorrências dos condomínios em que quem chama é gestor ativo (para os outros, lista vazia), sem os relatos de grupo (só a principal), das mais novas para as mais antigas: `id`, `condominio_id`, `condominio_nome`, `local`, `descricao`, `status`, `urgencia_atual`, `categoria_atual`, `created_at`, `registrado_por_nome`, `concluido_em`, `titulo_curto` |
| `recusar_solicitacao_condominio(p_solicitacao_id, p_motivo)` | admin. Para depois da Sprint 1 |
| `recusar_solicitacao_vinculo(p_solicitacao_id, p_motivo)` | gestor ativo do condomínio |
| `registrar_ocorrencia(p_descricao, p_local, p_condominio_id)` | morador (ou funcionário) com vínculo ativo. Grava em nome de quem chama, com status `novo`. A descrição tem de 20 a 800 caracteres, sem contar os espaços das pontas (o mínimo é só desta função, SQUAD1-171). `p_local` é opcional; `p_condominio_id` só é exigido de quem tem vínculo ativo em mais de um condomínio |
| `registrar_ocorrencia_gestor(p_condominio_id, p_descricao, p_origem, p_local, p_relatado_por)` | gestor ativo do condomínio. Grava em nome de quem chama, com status `novo`. `p_origem`: `whatsapp`, `telefone`, `presencial` ou `vistoria`. `p_relatado_por` é opcional e precisa ser morador ou funcionário ativo do mesmo condomínio (vínculo do tipo `funcionario`, não a tabela `funcionarios`) |
| `tarefas_abertas_do_link(p_token, p_delegacao_id)` | quem tem o link (`anon` ou `authenticated`). Pelo link de uma tarefa ativa ou encerrada com o funcionário há no máximo 30 dias (nunca revogada), as tarefas abertas do mesmo funcionário no mesmo condomínio: `delegacao_id`, `eh_esta` (a tarefa aberta na tela; sem `p_delegacao_id`, a do link), `nome_condominio`, `titulo` (título curto ou o relato), `urgencia`, `local` e `delegada_em`. Ordem: Urgente, Alta, Normal, Baixa, sem prioridade e, na mesma prioridade, a mais antiga primeiro. Funcionário desativado: erro `42501` com o aviso de acesso encerrado (SQUAD1-131) |
| `tirar_do_grupo(p_ocorrencia_id)` | gestor ativo do condomínio. O relato volta a ser uma ocorrência sozinha, com status `novo`, e volta para a fila. Não vale para grupo concluído |
| `ver_tarefa(p_token)` | quem tem o link (`anon` ou `authenticated`). Devolve a situação: `ativa` com nome do condomínio, local e descrição; `concluida` ou `revogada` sem dados da tarefa. Token inválido ou inexistente resulta em lista vazia |
| `ver_tarefa_do_link(p_token, p_delegacao_id)` | quem tem o link (`anon` ou `authenticated`). Como `ver_tarefa`, com `titulo_curto` e `urgencia` da tarefa que vale. Sem `p_delegacao_id`, a tarefa do link; com ele, uma tarefa escolhida na lista, se for do mesmo funcionário ativo e do mesmo condomínio (SQUAD1-131) |

Ninguém aprova, recusa ou encerra o próprio pedido ou vínculo. Motivo é obrigatório na recusa e
no encerramento.

### Classificação pela IA

- O gatilho `classificar_ocorrencia` (`after insert` em `ocorrencias`) chama
  `private.avisar_ai_service()`, que envia `{id, descricao, local}` para `<ai_service_url>/webhook`
  pelo `pg_net`, com o cabeçalho `X-Webhook-Secret`. Nada de quem registrou sai do banco.
- `ai_service_url` e `ai_webhook_secret` ficam no Vault de cada banco (passo a passo no
  `README.md` da raiz). Sem eles, ou se o `pg_net` falhar, a ocorrência é registrada normalmente
  e fica sem prioridade ("Aguardando triagem"). A rede de segurança é `classificar_pendentes()`,
  que o painel do gestor chama ao abrir (mesmo Vault e mesmo segredo, rota
  `<ai_service_url>/classificar-pendentes`).
- O gatilho `embedding_ao_concluir` (`after update of status` em `ocorrencias`, só quando muda para `concluido`) chama `private.avisar_ai_service_conclusao()`, que envia só `{id}` para `<ai_service_url>/embedding`, com o mesmo Vault e o mesmo segredo (SQUAD1-116).
  Sem Vault ou com falha no `pg_net`, a conclusão segue normal.
  No máximo um aviso a cada 10 minutos por ocorrência (`private.embedding_conclusao_controle`).
- O schema `private` guarda funções internas: sem acesso para `anon` e `authenticated` e fora da API.
- O Supabase dá a `anon` e `authenticated` acesso ao schema `net` do `pg_net`, onde o segredo fica
  até o envio, e uma migração não consegue tirar. Ele só fica protegido porque a API não expõe `net`:
  nunca inclua `net` ou `extensions` nos schemas da API (`config.toml` ou painel).

| Função | Quem pode |
| --- | --- |
| `bot_abrir_chamado(p_celular, p_descricao, p_local, p_condominio_id, p_imovel_id, p_conversa_id)` | só a `service_role` (`ai-service`, SQUAD1-142). Exige morador aprovado com vínculo ativo; grava ocorrência com `origem = 'whatsapp'`, devolve `ocorrencia_id` e `numero` e vincula a conversa quando informada |
| `bot_atualizar_chamado(p_celular, p_ocorrencia_id, p_descricao_complemento, p_local)` | só a `service_role` (`ai-service`, SQUAD1-142). Completa descrição/local apenas de emergência aberta pelo morador via WhatsApp antes da conclusão |
| `bot_consultar_chamados(p_celular, p_apenas_abertos)` | só a `service_role` (`ai-service`, SQUAD1-142). Lista chamados do morador aprovado com `numero` e `status`, sem expor prioridade nem título curto |
| `bot_identificar_morador(p_celular)` | só a `service_role` (`ai-service`, SQUAD1-142). Normaliza o celular com 9º dígito (`S3.1`/`S3.3`) e devolve `aprovado` (condomínios, unidades e chamados abertos sem prioridade), `pendente` ou `nao_cadastrado` |
| `bot_ler_conversa_recente(p_celular)` | só a `service_role` (`ai-service`, SQUAD1-164). Devolve as 10 últimas mensagens (`direcao`, `conteudo`), de até 3 horas, da conversa aberta e ainda sem chamado do próprio celular, para o bot refazer o histórico depois de um reinício. As tabelas continuam fechadas para a `service_role` |
| `bot_registrar_emergencia(p_celular, p_descricao, p_local, p_condominio_id, p_imovel_id, p_conversa_id)` | só a `service_role` (`ai-service`, SQUAD1-142). Só para morador aprovado: grava ocorrência `urgente` (`seguranca`), registra classificação inicial e dispara o alerta da `S3.3` pelo gatilho normal |
| `bot_anexar_foto(p_celular, p_ocorrencia_id, p_storage_path, p_tipo_mime, p_tamanho_bytes)` | só a `service_role` (`ai-service`, SQUAD1-162). Liga ao chamado a foto já enviada ao bucket `fotos_chamados`: só no chamado `whatsapp` deste celular aberto na última hora, JPEG, PNG ou WebP, até 5 MB, caminho na pasta do chamado e no máximo 3 por chamado |
| `bot_registrar_mensagem_conversa(p_celular, p_direcao, p_conteudo, p_conversa_id, p_message_sid)` | só a `service_role` (`ai-service`, SQUAD1-142). Guarda todas as mensagens (`entrada`/`saida`) das conversas do WhatsApp, inclusive de celulares não cadastrados |
| `dados_da_sugestao(p_ocorrencia_id)` | só a `service_role` (o ai-service; o front nunca chama). Devolve um JSON com o `status`, a `categoria` (`categoria_atual`) e os `funcionarios` ativos do condomínio da ocorrência (`id`, `nome`, `funcao` e `tarefas_abertas`, que são as delegações `ativa`), em ordem de nome. Nulo se a ocorrência não existe. Não devolve o celular nem nada da delegação além da contagem (SQUAD1-119) |
| `dados_do_embedding(p_ocorrencia_id)` | só a `service_role` (o ai-service; o front nunca chama). Devolve um JSON com `status`, `local`, `descricao` e `comentario` (o da última delegação `concluida`, ou nulo). Nulo se a ocorrência não existe. Nada de quem registrou, do funcionário nem do condomínio (SQUAD1-116) |
| `dados_do_resumo(p_ocorrencia_id)` | só a `service_role` (o ai-service). Se a ocorrência é um relato de grupo, usa a principal. Devolve `ocorrencia_id` e `condominio_id` da principal e `relatos` (a principal primeiro): `local`, `descricao`, `criado_em` e as últimas 40 mensagens da `conversa` do WhatsApp (`direcao`, `conteudo`). Nada de nome, celular, origem nem prioridade. Nulo se não existe (SQUAD1-169) |
| `gravar_classificacao(p_ocorrencia_id, p_urgencia, p_categoria, p_justificativa, p_origem, p_modelo_versao, p_titulo_curto)` | só a `service_role` (o ai-service; o front nunca chama). `p_urgencia`: `urgente`, `alta`, `normal` ou `baixa`. `p_origem`: `ia`, `regra`, `ia+trava` ou `regra+trava`. `p_modelo_versao` e `p_titulo_curto` (até 80 caracteres) são opcionais. Grava o histórico em `classificacoes_ia` (`status_processamento = 'sucesso'`) e atualiza `categoria_atual`, `titulo_curto` e `urgencia_atual`; se o gestor já definiu a prioridade (`definir_prioridade_ocorrencia`), a urgência dele fica. Se a ocorrência já foi classificada, devolve a classificação existente sem mudar nada |
| `gravar_embedding_ocorrencia(p_ocorrencia_id, p_embedding, p_modelo, p_com_conclusao)` | só a `service_role` (o ai-service). Valida vetor real de 768 dimensões, sem `NaN`/infinitos nem vetor nulo, e grava ou substitui o embedding da ocorrência em `embeddings_ocorrencia` (`p_com_conclusao` opcional, padrão `false`) |
| `gravar_sugestao_funcionario(p_ocorrencia_id, p_funcionario_id, p_motivo)` | só a `service_role` (o ai-service; o front nunca chama). Só com a ocorrência em `novo`. `p_funcionario_id` nulo quando ninguém serve; senão, precisa estar ativo e ser do mesmo condomínio. `p_motivo` é obrigatório, até 800 caracteres. Cada chamada grava outra linha em `sugestoes_funcionario` e devolve o `id` |
| `ocorrencias_sem_embedding(p_limite)` | só a `service_role` (o ai-service). Lista até `p_limite` (padrão 20, teto 100) `id`s de ocorrências criadas há mais de 2 minutos que ainda não têm embedding ou já estão concluídas com `com_conclusao = false`, das mais antigas para as mais novas |
| `dados_do_aviso_morador(p_aviso_id)` | só a `service_role` (`ai-service`, `SQUAD1-130`). Devolve situação, tipo (`encaminhada`/`concluida`), condomínio, título curto seguro, celular do morador e consumo diário no fuso de São Paulo; nunca expõe prioridade, número, relato, funcionário nem comentário |
| `reservar_aviso_morador(p_aviso_id, p_mensagens, p_limite_do_dia)` | só a `service_role` (`ai-service`, `SQUAD1-130`). Em `READ COMMITTED`, trava a cota global com `alertas_urgentes` (`pg_advisory_xact_lock(106, 1)`) e reserva o envio atômico (`ok`, `ocupado` ou `limite`) |
| `registrar_aviso_morador(p_aviso_id, p_situacao, p_detalhe, p_mensagens)` | só a `service_role` (`ai-service`, `SQUAD1-130`). Registra `enviado`, `simulado` ou `falha` respeitando as transições de `avisos_morador` |
| `listar_avisos_morador_parados(p_situacao)` | só a `service_role` (`ai-service`, `SQUAD1-130`). Lista avisos `pendente` ou `enviando` parados há mais de 5 minutos para conferência/recuperação |

## Estado atual

A migração `20261116000000_profiles.sql` foi editada uma única vez (18/11) para trocar os papéis
por `admin`, `gestor` e `morador`. A partir daqui, vale a regra de nunca editar migração.
O front (`web/src/auth/`) ainda usa `sindico` e precisa ser ajustado para `gestor` e `admin`.
