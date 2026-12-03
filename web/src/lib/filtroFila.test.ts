import { describe, expect, it } from 'vitest'
import { filtrarFila, TODOS } from './filtroFila'

const JACARANDA = 'c101'
const IPE = 'c102'

const itens = [
  { id: 'gas-jacaranda', condominio_id: JACARANDA, urgencia_atual: 'urgente' as const },
  { id: 'lampada-jacaranda', condominio_id: JACARANDA, urgencia_atual: 'normal' as const },
  { id: 'gas-ipe', condominio_id: IPE, urgencia_atual: 'urgente' as const },
  { id: 'triagem-jacaranda', condominio_id: JACARANDA, urgencia_atual: null },
]

const ids = (lista: { id: string }[]) => lista.map((o) => o.id)

describe('filtrarFila (SQUAD1-103)', () => {
  it('sem filtro mostra tudo, inclusive o que aguarda triagem', () => {
    expect(ids(filtrarFila(itens, TODOS, TODOS))).toEqual(ids(itens))
  })

  it('urgentes de um condomínio (cenário da história)', () => {
    expect(ids(filtrarFila(itens, JACARANDA, 'urgente'))).toEqual(['gas-jacaranda'])
  })

  it('só a prioridade, em todos os condomínios', () => {
    expect(ids(filtrarFila(itens, TODOS, 'urgente'))).toEqual(['gas-jacaranda', 'gas-ipe'])
  })

  it('só o condomínio, em todas as prioridades', () => {
    expect(ids(filtrarFila(itens, IPE, TODOS))).toEqual(['gas-ipe'])
  })

  it('ocorrência sem prioridade não aparece ao escolher uma prioridade', () => {
    for (const prioridade of ['urgente', 'alta', 'normal', 'baixa'] as const) {
      expect(ids(filtrarFila(itens, TODOS, prioridade))).not.toContain('triagem-jacaranda')
    }
  })

  it('combinação sem resultado devolve lista vazia', () => {
    expect(filtrarFila(itens, IPE, 'baixa')).toEqual([])
  })
})
