# web/ — front (React + TypeScript + Vite)

Siga também o `AGENTS.md` da raiz.

## Comandos

```bash
npm run dev       # http://localhost:5173 (ou docker compose up na raiz)
npm run lint      # oxlint
npm test          # testes (vitest), arquivos *.test.ts ao lado do código
npm run build     # checagem de tipos + build
```

## Estrutura

- `src/lib/supabase.ts` — único cliente Supabase. Importe daqui; não crie outro.
- `src/auth/AuthProvider.tsx` — sessão e perfil (`useAuth()` devolve `session`, `profile`,
  `loading`, `signIn`, `signOut`).
- `src/auth/RequireRole.tsx` — protege rotas por perfil.
- `src/auth/homeFor.ts` — tela inicial de cada perfil.
- `src/auth/cadastro.ts` — senha mínima, validação da senha e `criarConta()` dos cadastros.
- `src/pages/` — uma página por arquivo.
- `src/components/` — pedaços usados em mais de uma página (`MarcaCaixa`, `CamposDeAcesso`).
- `src/App.tsx` — todas as rotas.
- `src/lib/agrupamento.ts` — regras da seleção para agrupar ocorrências no quadro (quem pode ser marcada, qual fica como principal e a contagem de relatos).
- `src/lib/aprovacaoEmLote.ts` — aprovação de vários cadastros, um por vez, com as falhas de cada um.
- `src/lib/cnpj.ts` — máscara e limpeza de CNPJ, com letras e números (`limparCnpj`, `formatarCnpj`).
- `src/lib/validacao.ts` — limites dos campos de texto (`LIMITE_*`, use no `maxLength`), espaços sobrando (`normalizarEspacos`), nome de pessoa (`validarNomePessoa`) e dígitos verificadores do CNPJ com letras e números (`cnpjValido`). As mesmas regras estão no banco (`SQUAD1-172`).
- `src/lib/celular.ts` — máscara do celular e conversão para o formato do WhatsApp
  (`5511999998888`, como o banco guarda).
- `src/lib/paginacao.ts` — leitura em blocos de 1000 (`lerTudo`, passa do corte do Supabase)
  e página de 10 itens (`paginar`) das listas; os botões ficam em `src/components/Paginacao.tsx`.
- `src/lib/sugestaoFuncionario.ts` — seleção da sugestão mais recente, ordenação da janela
  de delegar, responsáveis gestores e mensagens de erro na delegação e assunção.
- `src/lib/tarefasAbertas.ts` — lista de tarefas abertas do funcionário pelo link da tarefa,
  texto do aviso e caminhos das tarefas.
- `src/lib/tempo.ts` — tempo relativo e data completa para listas.
- `src/lib/whatsapp.ts` — mensagem e links do WhatsApp e da tarefa, na delegação.

## Rotas

| Rota | Quem acessa | Tela |
| --- | --- | --- |
| `/login` | Público | Login |
| `/quadro` | `gestor` | Quadro de ocorrências, com filtros por condomínio e por prioridade, seleção para agrupar ocorrências (`rpc('juntar_ocorrencias')`) e aprovação/recusa de cadastros pendentes. O parâmetro `?ocorrencia=<id>` abre o relato da ocorrência acima da fila |
| `/condominios` | `gestor` | Cadastro (`rpc('cadastrar_condominio')`) e lista dos condomínios do gestor |
| `/funcionarios` | `gestor` | Cadastro (`rpc('cadastrar_funcionario')`), lista e desativação (`rpc('desativar_funcionario')`) dos funcionários dos condomínios do gestor |
| `/minhas-ocorrencias` | `morador` | Ocorrências do morador |
| `/sem-acesso` | Logado sem perfil | Acesso ainda não liberado |
| `/tarefa/:token` | Público (quem tem o link) | Tarefa delegada ao funcionário: ver e concluir (`rpc('ver_tarefa_do_link')`, com `rpc('ver_tarefa')` se a migração ainda não existir, e `rpc('concluir_tarefa')`), o aviso "Você tem mais N tarefas abertas" (`rpc('tarefas_abertas_do_link')`, SQUAD1-131) e os casos parecidos já resolvidos (`rpc('casos_parecidos_da_tarefa')`; conclui com `p_compartilhavel: true`, SQUAD1-118). O `vercel.json` manda `Referrer-Policy: no-referrer` nessa rota, para o token não vazar |
| `/tarefa/:token/abertas` | Público (quem tem o link) | Suas tarefas abertas: as tarefas abertas do funcionário no condomínio do link, por prioridade (`rpc('tarefas_abertas_do_link')`). Funcionário desativado vê "Acesso encerrado" (SQUAD1-131) |
| `/tarefa/:token/abertas/:delegacaoId` | Público (quem tem o link) | Outra tarefa escolhida na lista: a mesma tela da tarefa, com `rpc('ver_tarefa_do_link')`, `rpc('concluir_tarefa_da_lista')` e `rpc('casos_parecidos_da_tarefa_da_lista')` (SQUAD1-131) |

## Design

- **Leia o `web/DESIGN.md` antes de criar ou mudar qualquer tela.** Ele define cores,
  tipografia, componentes e as classes CSS prontas.
- CSS puro. Cores, tamanhos, espaços e raios só via variáveis de `src/styles/tokens.css`;
  nunca um valor solto (`#0f766e`, `13px`) no código.
- Reaproveite as classes de `src/index.css` (`.botao`, `.campo`, `.cartao`, `.etiqueta-*`...).
  Estilo específico de uma tela vai num `.css` ao lado da página, ainda usando os tokens.
- Ícones: `lucide-react`. Fonte: Inter (já carregada).
- Referência visual: `docs/prototipo/`. Use para layout e visual; os campos seguem a história.

## Padrões

- Nova página: siga a skill `.claude/skills/nova-tela/SKILL.md`.
- Toda página que busca dados trata três estados: carregando, erro e lista vazia.
- Lista que cresce com o uso lê com `lerTudo` (com `.order` estável e `.range`) e mostra 10
  por vez com `paginar` e `<Paginacao>` (SQUAD1-171). Uma consulta sem `.range` para em 1000 linhas.
- Mensagens de erro para o usuário em português e sem detalhe técnico; o detalhe vai para o
  `console.error`.
- `RequireRole` só controla navegação. Nunca confie nele para esconder dados: quem garante o
  acesso é o RLS.
- Componentes de função com hooks. Sem biblioteca nova sem combinar com o time.
- Variáveis de ambiente começam com `VITE_` e precisam estar em `src/env.d.ts` e no
  `.env.example`.
