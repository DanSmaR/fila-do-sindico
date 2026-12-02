// Aprovação de vários cadastros de uma vez (SQUAD1-101). Cada um passa pela mesma função do
// banco da aprovação individual (aprovar_solicitacao_vinculo), um por um: um cadastro que
// falha não impede os outros, e a regra continua toda no banco.

export type ResultadoDoLote = {
  aprovados: string[]
  falhas: { id: string; mensagem: string }[]
}

// (id) -> mensagem de erro para o gestor, ou null se aprovou.
export type Aprovador = (id: string) => Promise<string | null>

export async function aprovarEmLote(ids: string[], aprovar: Aprovador): Promise<ResultadoDoLote> {
  const resultado: ResultadoDoLote = { aprovados: [], falhas: [] }
  for (const id of ids) {
    let mensagem: string | null
    try {
      mensagem = await aprovar(id)
    } catch {
      mensagem = 'Não foi possível aprovar a solicitação. Tente de novo.'
    }
    if (mensagem === null) resultado.aprovados.push(id)
    else resultado.falhas.push({ id, mensagem })
  }
  return resultado
}
