# Ferramentas do bot de WhatsApp (`SQUAD1-142`)

Data: 05/12/2026

## Decisões

| Decisão | Motivo |
| --- | --- |
| Regras de autorização e validação garantidas no Postgres via funções `bot_*` exclusivas da `service_role` (`private.bot_resolver_morador_e_destino`) | Mesmo se o agente de IA tentar chamar uma ferramenta para celular pendente ou não cadastrado, o banco recusa (`42501`) e não grava nada |
| Normalização idêntica à `S3.1`/`S3.3` removendo o prefixo `whatsapp:` antes de chamar `private.normalizar_celular_whatsapp` | Aceita tanto o formato bruto do Twilio quanto números digitados ou sem o 9º dígito, mantendo compatibilidade com `profiles.celular` |
| Adição de `ocorrencias.numero` sequencial (`generated always as identity`, único) e leitura das próprias ocorrências `origem = 'whatsapp'` liberada apenas para `profiles.role = 'morador'` | Permite exibir número legível do chamado ao morador e mantém a regra de que ex-gestor perde acesso às ocorrências que registrou como gestor |
| Emergência pelo WhatsApp grava `urgencia_atual = 'urgente'`, `categoria_atual = 'seguranca'` e registro inicial em `classificacoes_ia` | Dispara imediatamente o alerta da `S3.3` pelo gatilho normal e impede que `gravar_classificacao` reduza a urgência depois |
| Novas tabelas `conversas_whatsapp` e `mensagens_whatsapp` (imutável por gatilho `SQUAD1-91`), com leitura apenas ao gestor ativo quando vinculadas a ocorrência | Registra todas as conversas (inclusive de não cadastrados) sem expor atendimentos avulsos no painel |
| Camada Python `ai-service/app/bot_ferramentas.py` reutilizando `app.banco._cliente()` e mapeando status para os rótulos de `MinhasOcorrencias` (`Pendente`, `Em análise`, `Resolvido`) sem campo de prioridade | Centraliza as ferramentas do agente (`SQUAD1-141`) sem tocar nos arquivos da `PR #86` (`SQUAD1-102`) |
