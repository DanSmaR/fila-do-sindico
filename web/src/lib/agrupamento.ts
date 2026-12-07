// Regras da seleção para agrupar ocorrências no quadro (SQUAD1-128, história SQUAD1-124).
// A regra de verdade está em juntar_ocorrencias, no banco; aqui é só para guiar o gestor.

type Status = 'novo' | 'em_andamento' | 'delegado' | 'concluido'

export type OcorrenciaAgrupavel = {
  id: string
  condominio_id: string
  status: Status
  created_at: string
}

// Mesma ordem do banco: a mais avançada no fluxo fica como principal.
const AVANCO: Record<Status, number> = { delegado: 0, em_andamento: 1, novo: 2, concluido: 3 }

// A principal é a mais avançada (Delegado, Em andamento, Novo) e, no empate, a mais antiga.
export function escolherPrincipal<T extends OcorrenciaAgrupavel>(selecionadas: T[]): T | null {
  if (selecionadas.length === 0) return null
  return [...selecionadas].sort(
    (a, b) =>
      AVANCO[a.status] - AVANCO[b.status] ||
      a.created_at.localeCompare(b.created_at) ||
      a.id.localeCompare(b.id),
  )[0]
}

// Por que a ocorrência não pode entrar na seleção, ou null se pode.
export function motivoParaNaoSelecionar(
  ocorrencia: OcorrenciaAgrupavel,
  selecionadas: OcorrenciaAgrupavel[],
): string | null {
  if (ocorrencia.status === 'concluido') return 'Concluída não pode ser agrupada.'
  const outra = selecionadas.find((s) => s.id !== ocorrencia.id)
  if (outra && outra.condominio_id !== ocorrencia.condominio_id) {
    return 'Só dá para agrupar ocorrências do mesmo condomínio.'
  }
  return null
}

// Quantos relatos cada principal tem, contando ela mesma ("3 relatos" = a principal e mais 2).
export function relatosPorPrincipal(grupos: { principal_id: string }[]): Record<string, number> {
  const contagem: Record<string, number> = {}
  for (const g of grupos) contagem[g.principal_id] = (contagem[g.principal_id] ?? 1) + 1
  return contagem
}
