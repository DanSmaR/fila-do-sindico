# pgvector e busca de casos parecidos (SQUAD1-108)

Data: 02/12/2026

## Produto e acesso

| Decisão | Motivo |
| --- | --- |
| A busca devolve até 3 ocorrências concluídas com semelhança de cosseno maior ou igual a `0.72`, valendo para qualquer prioridade | Atende a história S3.4 (SQUAD1-98) e evita mostrar casos desconexos quando nada é parecido |
| O limiar `0.72` foi definido como ponto de partida calibrável | Depois da integração com os embeddings reais da Gemini (`gemini-embedding-001`) sobre os casos da demo (SQUAD1-109), o valor pode ser ajustado se necessário |
| O escopo da busca é sempre a carteira de condomínios ativos de um síndico específico (`p_gestor_id`), e nunca todos os gestores do condomínio da ocorrência | Quando dois gestores compartilham um condomínio, nenhum vê casos concluídos de outros condomínios administrados apenas pelo colega |
| Morador, funcionário sem vínculo de gestor, visitante e admin recebem lista vazia na busca | Cumpre o isolamento entre carteiras de síndicos; a página da tarefa do funcionário (SQUAD1-118) usa função própria sobre `private.casos_parecidos` |

## Técnica

| Decisão | Motivo |
| --- | --- |
| Extensão `pgvector` instalada no schema `extensions` e coluna `embedding extensions.vector(768)` com índice HNSW (`vector_cosine_ops`) em `public.embeddings_ocorrencia` | Alinhado ao contrato das SQUAD1-116 e 118 (`gemini-embedding-001`, 768 dimensões) mantendo `extensions` fora dos schemas expostos pela API |
| Contratos exatos `gravar_embedding_ocorrencia(p_ocorrencia_id, p_embedding, p_modelo, p_com_conclusao)` e `ocorrencias_sem_embedding(p_limite)` para o `ai-service` | Permite integrar as PRs da S3.4 sem ajustes de assinatura e filtra ocorrências com mais de 2 minutos para não duplicar o webhook |
| `buscar_casos_parecidos` lê `titulo_curto` via `to_jsonb(o) ->> 'titulo_curto'` | Mantém esta entrega independente da `SQUAD1-105` enquanto a PR #68 está em revisão e passa a preencher o título automaticamente assim que ela entrar em `develop` |

## Privacidade

| Decisão | Motivo |
| --- | --- |
| `public.embeddings_ocorrencia` fica fora de `ocorrencias`, com RLS ligado e sem acesso direto para `anon`, `authenticated` nem `service_role` | Evita exposição direta de vetores ou vazamento por permissão de coluna para moradores |
| Somente `service_role` executa `gravar_embedding_ocorrencia` e `ocorrencias_sem_embedding`; `private.casos_parecidos` fica inacessível pela API | Separa leitura/escrita do serviço de IA das consultas autenticadas do painel (`buscar_casos_parecidos`) |
