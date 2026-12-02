// Prioridades da ocorrência, na ordem da fila: os mesmos valores do banco (urgencia_atual).
// Ficam fora dos componentes para o seletor do card (SQUAD1-64) e o filtro do quadro
// (SQUAD1-103) usarem a mesma lista.

export type Urgencia = 'urgente' | 'alta' | 'normal' | 'baixa'

export const URGENCIAS: Urgencia[] = ['urgente', 'alta', 'normal', 'baixa']

export const ROTULO_URGENCIA: Record<Urgencia, string> = {
  urgente: 'Urgente',
  alta: 'Alta',
  normal: 'Normal',
  baixa: 'Baixa',
}
