import type { Urgencia } from './prioridade'

// Valor dos filtros do quadro que não filtra nada (a visão padrão do painel).
export const TODOS = 'todos'

type OcorrenciaFiltravel = { condominio_id: string; urgencia_atual: Urgencia | null }

// Filtros do quadro do gestor, só de interface, sobre o que o banco já devolveu: condomínio
// (SQUAD1-31) e prioridade (SQUAD1-103). Os dois se combinam e valem para as quatro colunas.
// Ocorrência ainda sem prioridade ("Aguardando triagem") só aparece em "Todas as prioridades".
export function filtrarFila<T extends OcorrenciaFiltravel>(
  itens: T[],
  condominio: string,
  prioridade: Urgencia | typeof TODOS,
): T[] {
  return itens.filter(
    (o) =>
      (condominio === TODOS || o.condominio_id === condominio) &&
      (prioridade === TODOS || o.urgencia_atual === prioridade),
  )
}
