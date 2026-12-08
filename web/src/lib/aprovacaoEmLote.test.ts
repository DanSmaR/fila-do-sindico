import { describe, expect, it } from 'vitest'
import { aprovarEmLote } from './aprovacaoEmLote'

describe('aprovarEmLote (SQUAD1-101)', () => {
  it('aprova todos os selecionados (cenário "Aprovar em massa")', async () => {
    const chamados: string[] = []
    const resultado = await aprovarEmLote(['a', 'b', 'c'], async (id) => {
      chamados.push(id)
      return null
    })
    expect(resultado).toEqual({ aprovados: ['a', 'b', 'c'], falhas: [] })
    expect(chamados).toEqual(['a', 'b', 'c'])
  })

  it('aprova um por um, na ordem, sem chamar em paralelo', async () => {
    let emAndamento = 0
    let maximo = 0
    await aprovarEmLote(['a', 'b', 'c'], async () => {
      emAndamento += 1
      maximo = Math.max(maximo, emAndamento)
      await new Promise((r) => setTimeout(r, 1))
      emAndamento -= 1
      return null
    })
    expect(maximo).toBe(1)
  })

  it('um que falha não impede os outros e guarda a mensagem', async () => {
    const resultado = await aprovarEmLote(['a', 'b', 'c'], async (id) =>
      id === 'b' ? 'A solicitação já foi analisada.' : null,
    )
    expect(resultado.aprovados).toEqual(['a', 'c'])
    expect(resultado.falhas).toEqual([{ id: 'b', mensagem: 'A solicitação já foi analisada.' }])
  })

  it('erro inesperado vira mensagem genérica, sem detalhe técnico', async () => {
    const resultado = await aprovarEmLote(['a'], async () => {
      throw new Error('falha de rede')
    })
    expect(resultado.falhas).toEqual([
      { id: 'a', mensagem: 'Não foi possível aprovar a solicitação. Tente de novo.' },
    ])
  })

  it('lista vazia não chama nada', async () => {
    let chamou = false
    const resultado = await aprovarEmLote([], async () => {
      chamou = true
      return null
    })
    expect(chamou).toBe(false)
    expect(resultado).toEqual({ aprovados: [], falhas: [] })
  })
})
