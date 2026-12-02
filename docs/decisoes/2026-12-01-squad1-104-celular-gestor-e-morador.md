# Celular do gestor e do morador (SQUAD1-104)

Data: 01/12/2026

## Produto e acesso

| Decisão | Motivo |
| --- | --- |
| Todo novo cadastro de `gestor` ou `morador` exige `celular` com DDD no `handle_new_user()` | O alerta de urgente (S3.3) precisa do celular do gestor e o futuro chatbot (Sprint 4) identifica o morador pelo número |
| A coluna `profiles.celular` permanece anulável no esquema | Contas legadas criadas em `stage` e `prod` antes da migração não devem quebrar a aplicação da migração |
| Um mesmo celular não pode pertencer a dois moradores ativos no mesmo condomínio | Permite o mesmo número em condomínios diferentes, libera reuso após encerramento do vínculo e evita que um pedido pendente falso bloqueie o cadastro do dono real (conflitos entre pendentes são barrados em `aprovar_solicitacao_vinculo()`) |

## Técnica

| Decisão | Motivo |
| --- | --- |
| O banco normaliza e grava o celular no formato canônico `55` + DDD + `9` + 8 dígitos (`private.normalizar_celular_whatsapp`) | Mantém o mesmo padrão de `funcionarios.celular` (`5511999998888`) e trata números antigos sem o 9º dígito preservando o DDD `55` |
| A checagem de duplicidade usa `pg_advisory_xact_lock` por `(condominio_id, celular)` no `handle_new_user()` e na `aprovar_solicitacao_vinculo()` | Evita condição de corrida em aprovações e cadastros simultâneos para o mesmo condomínio |
| Exposição da RPC `public.celular_morador_disponivel(p_condominio_id, p_celular)` retornando `boolean` | O `supabase.auth.signUp()` mascara exceções do trigger (`23505`) em erro HTTP 500 genérico (`Database error saving new user`), enquanto `handle_new_user()` e `aprovar_solicitacao_vinculo()` seguem como travas definitivas no banco |

## Privacidade

| Decisão | Motivo |
| --- | --- |
| Não foi concedido `grant update (celular)` em `public.profiles` para `authenticated` | Impede que o usuário troque o celular direto pela API burlando normalização e unicidade por condomínio |
| `profiles_gestor_ver_pessoas_do_condominio` restrita a vínculos ativos e vigentes ou pedidos `pendente` | Evita que o gestor veja o celular de ex-moradores ou de solicitantes já recusados no condomínio |
| `service_role` não recebe `grant select` direto em `public.profiles` nem `public.vinculos` nesta migração | Princípio do menor privilégio: futuras tarefas (como os alertas da S3.3) leem apenas o necessário por funções `security definer` |
| `grant execute` na `celular_morador_disponivel` para `anon` e `authenticated` | Devolve somente `boolean` (zero dados pessoais e checando apenas moradores ativos, sem expor pedidos pendentes), valida `condominio_aceita_cadastro` com erro uniforme e atende à exigência da `SQUAD1-111` de avisar no cadastro sem abrir acesso direto às tabelas |
