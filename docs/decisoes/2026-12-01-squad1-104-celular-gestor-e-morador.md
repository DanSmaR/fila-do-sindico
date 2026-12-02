# Celular do gestor e do morador (SQUAD1-104)

Data: 01/12/2026

## Produto e acesso

| Decisão | Motivo |
| --- | --- |
| Todo novo cadastro de `gestor` ou `morador` exige `celular` com DDD no `handle_new_user()` | O alerta de urgente (S3.3) precisa do celular do gestor e o futuro chatbot (Sprint 4) identifica o morador pelo número |
| A coluna `profiles.celular` permanece anulável no esquema | Contas legadas criadas em `stage` e `prod` antes da migração não devem quebrar a aplicação da migração |
| Um mesmo celular não pode estar em dois cadastros de morador ativos ou pendentes no mesmo condomínio | Permite o mesmo número em condomínios diferentes e libera reuso se o vínculo anterior for encerrado ou o pedido for recusado |

## Técnica

| Decisão | Motivo |
| --- | --- |
| O banco normaliza e grava o celular no formato canônico `55` + DDD + `9` + 8 dígitos (`private.normalizar_celular_whatsapp`) | Mantém o mesmo padrão de `funcionarios.celular` (`5511999998888`) e trata números antigos sem o 9º dígito preservando o DDD `55` |
| A checagem de duplicidade usa `pg_advisory_xact_lock` por `(condominio_id, celular)` no `handle_new_user()` e na `aprovar_solicitacao_vinculo()` | Como a unicidade depende de vínculo ativo ou solicitação pendente no condomínio, a trava evita condição de corrida em cadastros simultâneos |
| Exposição da RPC `public.celular_morador_disponivel(p_condominio_id, p_celular)` retornando `boolean` | O `supabase.auth.signUp()` mascara exceções do trigger (`23505`) em erro HTTP 500 genérico (`Database error saving new user`), enquanto `handle_new_user()` e `aprovar_solicitacao_vinculo()` seguem como travas definitivas no banco |

## Privacidade

| Decisão | Motivo |
| --- | --- |
| Não foi concedido `grant update (celular)` em `public.profiles` para `authenticated` | Impede que o usuário troque o celular direto pela API burlando normalização e unicidade por condomínio |
| `service_role` recebeu `grant select` em `public.profiles` e `public.vinculos` | Prepara a leitura do celular pelo `ai-service` no envio de alertas (S3.3) sem expor dados a `anon` nem ampliar políticas de `authenticated` |
| `grant execute` na `celular_morador_disponivel` para `anon` e `authenticated` | Devolve somente `boolean` (zero dados pessoais), valida `condominio_aceita_cadastro` com erro uniforme sem revelar condomínios inexistentes/inativos e não abre acesso direto às tabelas para `anon` |
