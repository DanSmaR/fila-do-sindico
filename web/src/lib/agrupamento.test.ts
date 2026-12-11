import { describe, expect, it } from 'vitest'
import { escolherPrincipal, motivoParaNaoSelecionar, relatosPorPrincipal } from './agrupamento'

type Status = 'novo' | 'em_andamento' | 'delegado' | 'concluido'

function ocorrencia(id: string, condominio_id: string, status: Status, created_at: string) {
  return { id, condominio_id, status, created_at }
}

const bomba = ocorrencia('a', 'jacaranda', 'em_andamento', '2026-12-02T10:00:00Z')
const torneira = ocorrencia('b', 'jacaranda', 'novo', '2026-12-01T10:00:00Z')
const barulho = ocorrencia('c', 'jacaranda', 'novo', '2026-12-02T08:00:00Z')
const portao = ocorrencia('d', 'jacaranda', 'delegado', '2026-12-02T12:00:00Z')
const ipe = ocorrencia('e', 'ipe', 'novo', '2026-12-01T10:00:00Z')
const concluida = ocorrencia('f', 'jacaranda', 'concluido', '2026-11-01T10:00:00Z')

describe('escolherPrincipal', () => {
  it('fica com a mais avançada no fluxo', () => {
    expect(escolherPrincipal([torneira, bomba, barulho])?.id).toBe('a')
    expect(escolherPrincipal([bomba, portao])?.id).toBe('d')
  })

  it('no empate, fica com a mais antiga', () => {
    expect(escolherPrincipal([barulho, torneira])?.id).toBe('b')
  })

  it('sem seleção, não tem principal', () => {
    expect(escolherPrincipal([])).toBeNull()
  })
})

describe('motivoParaNaoSelecionar', () => {
  it('aceita do mesmo condomínio', () => {
    expect(motivoParaNaoSelecionar(torneira, [bomba])).toBeNull()
    expect(motivoParaNaoSelecionar(torneira, [])).toBeNull()
  })

  it('recusa de outro condomínio', () => {
    expect(motivoParaNaoSelecionar(ipe, [bomba])).toBe(
      'Só dá para agrupar ocorrências do mesmo condomínio.',
    )
  })

  it('recusa concluída', () => {
    expect(motivoParaNaoSelecionar(concluida, [])).toBe('Concluída não pode ser agrupada.')
  })

  it('a única selecionada pode ser desmarcada mesmo sendo a referência', () => {
    expect(motivoParaNaoSelecionar(ipe, [ipe])).toBeNull()
  })
})

describe('relatosPorPrincipal', () => {
  it('conta a principal junto com os relatos', () => {
    expect(
      relatosPorPrincipal([{ principal_id: 'a' }, { principal_id: 'a' }, { principal_id: 'd' }]),
    ).toEqual({ a: 3, d: 2 })
  })
})
