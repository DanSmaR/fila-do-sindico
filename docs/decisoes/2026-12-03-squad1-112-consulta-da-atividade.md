# Consulta da atividade da ocorrência (SQUAD1-112)

## Contrato para a SQUAD1-123

```ts
const { data, error } = await supabase.rpc('consultar_atividade_ocorrencia', {
  p_ocorrencia_id: ocorrenciaId,
})
```

Use o cliente Supabase da sessão do gestor e envie o UUID da ocorrência.
A RPC devolve uma lista, com uma linha por evento, da mais antiga à mais recente.
Preserve a ordem retornada, inclusive nos empates de horário.
Para um usuário autenticado sem vínculo de gestor ativo e vigente naquele condomínio, a lista vem vazia, assim como para um UUID inexistente.
Visitantes sem sessão recebem erro de permissão.

Cada linha traz `evento_id` (UUID do registro de origem), `tipo`, `ocorrido_em` (timestamp com fuso), `autor_id`, `autor_nome`, `autor_funcionario_id` e `dados` (objeto JSON).
Use `tipo` e `evento_id` juntos como chave da linha.
Para autores com conta, `autor_id` identifica o perfil e `autor_nome` traz seu nome atual.
Na conclusão pelo link, `autor_id` é nulo e `autor_funcionario_id` e `autor_nome` vêm do funcionário associado à delegação concluída naquele horário.
Quando a autoria não puder ser identificada nos registros, os campos de autor vêm nulos.

| Tipo | Origem | Campos em `dados` |
| --- | --- | --- |
| `registro` | Criação da ocorrência, com autoria de quem registrou | `origem` |
| `prioridade` | Prioridade confirmada ou alterada pelo gestor | `urgencia_definida`, `justificativa` (pode ser nula) |
| `status` | Mudança de status no histórico | `status_anterior`, `status_novo` |
| `delegacao` | Cada delegação, inclusive troca de funcionário | `funcionario_id`, `funcionario_nome` |
| `conclusao` | Cada transição para `concluido`, inclusive antes de uma reabertura | `status_anterior`, `status_novo` |
| `comentario` | Comentário interno do gestor | `texto` |

Uma delegação pode gerar também um evento de status quando muda a ocorrência para `delegado`.
Uma transição para `concluido` aparece uma vez, como `conclusao`.
Para horários iguais, o banco usa a ordem dos tipos na tabela acima e, dentro do tipo, o UUID do evento.
Os horários disponíveis no histórico têm precisão de transação.

A consulta reúne os eventos existentes por `UNION ALL`, sempre a partir da ocorrência autorizada.
A S3.3 pode acrescentar ali um tipo de evento para o alerta enviado, usando a mesma estrutura e controle de acesso.
A classificação da IA fica fora da atividade.

## Teste local

Rode `npx supabase db reset` e `npx supabase test db`.
O teste usa os dados do seed e reverte os seus próprios registros ao terminar.
