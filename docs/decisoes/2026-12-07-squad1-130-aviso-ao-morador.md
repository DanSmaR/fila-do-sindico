# Aviso ao morador quando o chamado anda (SQUAD1-130)

Data: 07/12/2026

| Decisão | Motivo |
| --- | --- |
| Nova tabela `public.avisos_morador` com `unique (ocorrencia_id, tipo)` para `'encaminhada'` e `'concluida'` | Garante no banco no máximo um aviso de cada tipo por ocorrência, mesmo que o status volte, sem acoplar com `alertas_urgentes` |
| Gatilhos em `ocorrencias`, `responsaveis_gestor` e `ocorrencias_agrupadas` criam avisos apenas para `origem in ('aplicativo', 'whatsapp')` com morador identificado | Cobre abertura pelo formulário e pelo bot (`S4.1`), delegação, "Eu cuido" e conclusão (inclusive em grupo), ignorando trocas de responsável, prioridade e "Em andamento" manual |
| Cota diária compartilhada (`private.mensagens_whatsapp_do_dia`) e trava global (`_envio` + `pg_advisory_xact_lock(106, 1)`) em `app/aviso_morador.py` | Reaproveita o envio e o intervalo de 3 segundos da Evolution API (`SQUAD1-115` / `SQUAD1-146`), somando alertas e avisos na proteção diária do chip (`LIMITE_POR_DIA`) |
| Mensagens com título curto seguro (`texto_seguro`), `*Sindicondo · <condomínio>*` e `<APP_URL>/minhas-ocorrencias` | Cumpre o layout da história e nunca expõe prioridade, número da ocorrência, relato livre, funcionário nem comentário |
