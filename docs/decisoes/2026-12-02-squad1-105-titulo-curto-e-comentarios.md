# Título curto e comentários do síndico (SQUAD1-105)

Data: 02/12/2026

## Produto e acesso

| Decisão | Motivo |
| --- | --- |
| `ocorrencias.titulo_curto` (e `classificacoes_ia.titulo_sugerido`) é opcional e aceita até 80 caracteres no banco | A IA gera até 60 caracteres na SQUAD1-113 e ocorrências antigas ou ainda não classificadas ficam com o campo nulo |
| Comentários internos do síndico aceitam de 1 a 800 caracteres, em qualquer status da ocorrência (inclusive concluída) | Permite registrar anotações operacionais antes e depois do fechamento, recusando textos vazios ou só com espaços |
| Só o gestor ativo do condomínio (`eh_gestor_aprovado`) lê e cria comentários; morador, funcionário, visitante e admin não leem nem escrevem | Cumpre os critérios de aceite da SQUAD1-105 e segue o padrão de `funcionarios` e `delegacoes` |

## Técnica

| Decisão | Motivo |
| --- | --- |
| `gravar_classificacao` remove a assinatura antiga de 6 argumentos e passa a aceitar `p_titulo_curto text default null` como 7º parâmetro | Mantém compatibilidade com o `ai-service` atual na `develop` enquanto libera a integração direta com a SQUAD1-113 sem ambiguidade no PostgREST (`PGRST203`) |
| `listar_ocorrencias_gestor()` passa a devolver também `titulo_curto` | Mantém `titulo_curto` fora do `select` direto de `authenticated` em `ocorrencias` e preserva o contrato existente da função |
| A tabela `comentarios_ocorrencia` é somente de inserção (gatilhos da SQUAD1-91) e escrita só por `adicionar_comentario_ocorrencia` | Garante autoria (`auth.uid()`), horário e trilha imutável de auditoria para a consulta de atividade (SQUAD1-112) |

## Privacidade

| Decisão | Motivo |
| --- | --- |
| Não foi concedido `select (titulo_curto)` em `public.ocorrencias` para `authenticated` | Como permissões por coluna valem para o papel inteiro, o morador não lê `titulo_curto` pela API direta e o gestor lê com segurança pela `listar_ocorrencias_gestor()` |
| `comentarios_ocorrencia` tem RLS de `select` exclusivo por `eh_gestor_aprovado(condominio_id)` e zero `grant` para `anon` | Impede leitura direta por visitantes, moradores de outro ou do mesmo condomínio e gestores de outros condomínios |
