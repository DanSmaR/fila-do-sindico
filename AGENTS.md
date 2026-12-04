# Fila do Síndico — instruções para agentes de IA

Lido por Claude Code (via `CLAUDE.md`), Codex e GitHub Copilot. Cada pasta tem um `AGENTS.md`
com detalhes próprios: `web/`, `ai-service/`, `supabase/`.

## O projeto

Fila única de ocorrências, priorizada por IA, para gestores (síndicos e administradoras) com
vários condomínios. Bootcamp Orion (New Rizon), entrega final em 11/12/2026.

Fluxo principal: o gestor cria a conta e cadastra condomínios → o morador se cadastra
escolhendo o condomínio → o gestor aprova → o morador registra ocorrências → o gestor vê as
ocorrências de todos os seus condomínios numa fila só (a IA prioriza a partir da Sprint 2).

| Pasta | Stack |
| --- | --- |
| `web/` | React + TypeScript + Vite, Supabase JS. Deploy na Vercel |
| `ai-service/` | Python 3.12 + FastAPI, gerenciado com uv. Deploy em container |
| `supabase/` | Postgres, Auth, Storage e RLS, via Supabase CLI |

## Comandos

```bash
npx supabase start && npx supabase db reset   # banco local (migrações + seed)
docker compose up --build                     # web (5173) + ai-service (8000)

cd web && npm run lint && npm run build       # front
cd ai-service && uv run ruff check . && uv run ruff format --check . && uv run pytest
npx supabase migration new <nome>             # nova migração
```

Antes de dizer que terminou: rode o lint e os testes da pasta que você alterou.

## Regras que não podem ser quebradas

1. **Nunca use a `service_role` key no front.** O front usa só a `anon key`; quem protege os
   dados é o RLS.
2. **O papel do usuário fica em `profiles.role`** (`admin`, `gestor`, `morador`), gravado pelo
   banco. Nunca leia ou grave papel em `user_metadata`: o usuário consegue alterá-lo.
3. **Toda mudança no banco é uma migração nova** em `supabase/migrations/`. Nunca edite uma
   migração que já foi aplicada em outro ambiente, e nunca altere o banco só pelo painel.
4. **Toda tabela nova nasce com RLS ligado e com políticas.** Siga a skill `nova-tabela`.
5. **Escritas sensíveis passam por funções do banco**, não por `update` livre do front
   (ex.: `aprovar_solicitacao_vinculo`: o gestor aprova ou recusa, nunca muda os dados do
   morador).
6. **Nenhuma chave ou senha no código.** Use `.env` / `.env.local` e atualize o `.env.example`.
7. **Não invente regra de negócio.** Se a história não diz, pergunte. Decisões tomadas ficam em
   `docs/decisoes/` (um arquivo por decisão) — leia antes de mudar comportamento.

## Modelo de dados (resumo)

Detalhes, regras de acesso e funções em `supabase/AGENTS.md`.

- `profiles` (1:1 com `auth.users`): `role`, `nome`, `celular` (`55` + DDD + 9 dígitos, obrigatório em novos cadastros de gestor e morador)
- `administradores_plataforma`: contas de admin (o banco grava `role = 'admin'`)
- `condominios`: `nome`, `cnpj` único; `imoveis`: `bloco` e `unidade` de cada condomínio
- `solicitacoes_vinculo`: pré-cadastro do morador — `status` (`pendente`, `aprovada`,
  `recusada`), `motivo_recusa`; o gestor do condomínio aprova ou recusa
- `vinculos`: quem acessa qual condomínio — `usuario_id`, `condominio_id`, `tipo`
  (`gestor`, `morador`, `funcionario`), `status` (`ativo`, `encerrado`), vigência
  (`inicio_vigencia`, `fim_vigencia`), `aprovado_por`, `encerrado_por`, `motivo_encerramento`;
  as unidades do morador ficam em `vinculos_imovel`
- `ocorrencias`: `condominio_id`, `registrado_por`, `local`, `descricao`, `status` (`novo`,
  `em_andamento`, `delegado` (só pela delegação, US 3), `concluido`), `origem` (`aplicativo` para a do morador; `whatsapp`, `telefone`,
  `presencial` ou `vistoria` para a do gestor), `relatado_por` (opcional), e `urgencia_atual`, `categoria_atual` (preenchidas pela IA a
  partir da Sprint 2, com o histórico em `classificacoes_ia`)
- `ocorrencias_agrupadas`: relatos do mesmo problema juntados a uma ocorrência principal; os relatos seguem o status da principal e saem da fila do gestor (`eventos_grupo` guarda quem juntou e quem tirou)
- `funcionarios`: contatos dos funcionários de cada condomínio, sem conta (`nome`, `celular`,
  `funcao`, `ativo`), cadastrados pelo gestor para a delegação; não usam `vinculos`
- `delegacoes`: ocorrência delegada a um funcionário pelo link do WhatsApp (US 3): `situacao`
  (`ativa`, `concluida`, `revogada`) e `comentario` do funcionário. Guarda só o hash do token;
  escrita só por funções
- `sugestoes_funcionario`, `decisoes_responsavel` e `responsaveis_gestor`: quem a IA sugere para resolver, o que o síndico decidiu e o síndico responsável ("Eu cuido").
  Só o gestor lê
- `alertas_urgentes`: um pedido de alerta por ocorrência urgente, visível ao gestor ativo do condomínio, com reserva e registro pela `service_role`.
- `comentarios_ocorrencia`: comentários internos do síndico nas ocorrências, visíveis só ao
  gestor ativo do condomínio e gravados só por função
- `embeddings_ocorrencia`: vetor de 768 dimensões de cada ocorrência (`pgvector`) para busca de
  casos parecidos, sem acesso direto pela API (leitura e escrita só por funções)

Acesso a um condomínio = vínculo `ativo` e vigente (nas políticas, use
`public.eh_gestor_aprovado(condominio_id)`). Uma conta tem um tipo só. Gestor vê os
condomínios em que tem vínculo ativo; morador vê as
próprias ocorrências. O painel do gestor mostra todos os condomínios juntos; filtrar por um
condomínio é opcional, nunca a visão padrão.

## Convenções

- Textos da interface, mensagens de erro e comentários em **português**. Nomes de tabelas e
  colunas em português, sem acento (`ocorrencias`, `condominio_id`).
- **Branches**: base `develop`; trabalho em `feature/squad1-123-descricao` (o código vem da
  issue do Linear), com PR para a `develop`. Promoção sempre por PR: `develop → stage`
  (homologação) e `stage → prod` (produção, com tag `vX.Y.Z`). A `stage` só recebe da `develop`;
  a `prod` só recebe da `stage` ou de `hotfix/squad1-123-descricao`, que sai da `prod` e depois
  entra também na `develop`. Não existem `main` nem `release/`.
- **PR que depende de outra ainda aberta**:
  1. Atualize a `develop` (`git switch develop` e `git pull`) e crie a branch da issue a partir
     dela: `git switch -c feature/squad1-XX-descricao`.
  2. Traga a branch da PR dependente por merge, por exemplo:
     `git merge origin/feature/squad1-YY-descricao`.
  3. Aponte a PR nova para `develop` (nunca para a branch da dependência), como rascunho,
     começando a descrição com `Depende da #YY`.
  4. Enquanto a dependência não entrar em `develop`, é esperado que o diff da PR nova também
     mostre os commits dela. Quando a PR dependente for atualizada durante a revisão, incorpore
     os novos commits com outro `git merge origin/feature/squad1-YY-descricao`.
  5. Se houver conflito com a `develop`, resolva com `git merge origin/develop`. Não faça rebase:
     as PRs apontam para `develop` e os merge commits preservam a ordem do Gitflow.
  Consulte também a seção "PR que depende de outra" no `README.md`.
- **Conventional Commits** em português: `feat: tela de cadastro do gestor`.
- **Documentação sem conflito** (detalhes em `docs/decisoes/2026-11-25-squad1-87-menos-conflitos-na-documentacao.md`):
  - decisão nova é um arquivo novo em `docs/decisoes/`, nunca uma seção num arquivo de outra issue;
  - tabelas de funções e listas de arquivos ficam em ordem alfabética: a linha nova entra no lugar dela, não no fim;
  - no Markdown, uma frase por linha, e nunca refaça as quebras de um parágrafo que você não mudou;
  - a PR que é base de outra tem prioridade na revisão e no merge;
  - PR aberta por mais de um dia traz a `develop` todo dia (`git merge origin/develop`).
- **Título de PR**: `tipo: descrição (SQUAD1-123)`, ex.: `feat: cadastro do gestor (SQUAD1-12)`.
  Vira a mensagem do merge commit na `develop` (merge comum, nunca squash: os commits da branch
  entram como estão, então cada um segue Conventional Commits). Preencha o template de PR, com
  prints se mudou tela.
- Mudanças pequenas e focadas na issue. Não refatore o que não foi pedido.
- Mudou tabela, rota ou variável de ambiente? Atualize o README da pasta.
- **Git remoto:** não faça push, abra/altere PR ou execute outra escrita remota sem autorização
  explícita da usuária. Use a identidade Git já configurada para ela e não a substitua.

## Skills e revisores

Passo a passo para tarefas que se repetem (formato do Claude Code, mas é Markdown comum: em
outras ferramentas, peça para "seguir o arquivo"):

- `.claude/skills/nova-tabela/SKILL.md` — criar ou alterar tabela com RLS
- `.claude/skills/nova-tela/SKILL.md` — criar uma página do front

Revisões focadas:

- `.claude/agents/revisor-rls.md` — procura vazamento de dados entre usuários nas migrações
- `.claude/agents/revisor-pr.md` — confere a definição de pronto antes de abrir a PR

## Para humanos usando IA

Revise todo código gerado e só abra PR com código que você consegue explicar. Políticas de
RLS sempre passam por revisão humana e pelo teste com dois usuários, mesmo que o revisor de IA
aprove.
