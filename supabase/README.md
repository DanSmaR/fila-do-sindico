# Banco do Fila do Síndico

As migrações versionam o Postgres, Auth, Storage e RLS.
Veja os comandos de configuração e reset local no [README da raiz](../README.md) e as regras de acesso em [AGENTS.md](AGENTS.md).
Depois de aplicar as migrações e o seed no banco local, rode `npx supabase test db` e `npx supabase db lint --local`.

## Alertas de ocorrência urgente

A tabela `alertas_urgentes` guarda um pedido por ocorrência, com leitura restrita ao gestor ativo e vigente do condomínio.
O banco pede o envio pela rota `/alerta` do ai-service usando os mesmos segredos da classificação no Vault.
Somente a `service_role` pode consultar o conteúdo do alerta, reservar, registrar o resultado ou listar alertas parados.
A consulta de atividade devolve o evento `alerta_enviado` com a quantidade de mensagens aceitas pela Evolution API (SQUAD1-146).
Veja o [contrato da SQUAD1-106](../docs/decisoes/2026-12-03-squad1-106-alerta-urgente.md).
