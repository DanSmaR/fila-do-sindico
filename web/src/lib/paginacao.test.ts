import { describe, expect, it } from 'vitest'
import { ITENS_POR_PAGINA, lerTudo, paginaDoItem, paginar, totalDePaginas } from './paginacao'

const numeros = (n: number) => Array.from({ length: n }, (_, i) => i + 1)

describe('paginar (SQUAD1-171)', () => {
  it('mostra 10 por página', () => {
    expect(ITENS_POR_PAGINA).toBe(10)
    const primeira = paginar(numeros(25), 1)
    expect(primeira.itens).toEqual(numeros(10))
    expect(primeira.totalPaginas).toBe(3)
  })

  it('a última página traz só o que sobrou', () => {
    expect(paginar(numeros(25), 3).itens).toEqual([21, 22, 23, 24, 25])
  })

  it('lista vazia ou curta tem uma página só', () => {
    expect(paginar([], 1)).toEqual({ itens: [], pagina: 1, totalPaginas: 1 })
    expect(paginar(numeros(10), 1).totalPaginas).toBe(1)
    expect(totalDePaginas(11)).toBe(2)
  })

  it('se a lista encolheu, fica na última página que ainda existe', () => {
    const atual = paginar(numeros(11), 5)
    expect(atual.pagina).toBe(2)
    expect(atual.itens).toEqual([11])
  })

  it('página zero ou inválida vira a primeira', () => {
    expect(paginar(numeros(30), 0).pagina).toBe(1)
    expect(paginar(numeros(30), Number.NaN).pagina).toBe(1)
  })
})

describe('paginaDoItem (SQUAD1-171)', () => {
  it('acha a página em que o item está', () => {
    const lista = numeros(25)
    expect(paginaDoItem(lista, (n) => n === 1)).toBe(1)
    expect(paginaDoItem(lista, (n) => n === 10)).toBe(1)
    expect(paginaDoItem(lista, (n) => n === 11)).toBe(2)
    expect(paginaDoItem(lista, (n) => n === 25)).toBe(3)
  })

  it('item que não está na lista: primeira página', () => {
    expect(paginaDoItem(numeros(50), (n) => n === 99)).toBe(1)
  })
})

describe('lerTudo (SQUAD1-171)', () => {
  // Simula o Supabase: devolve no máximo `limite` linhas por consulta, como o max_rows.
  function banco(total: number, limite: number) {
    const linhas = numeros(total)
    const pedidos: [number, number][] = []
    const consulta = async (inicio: number, fim: number) => {
      pedidos.push([inicio, fim])
      return { data: linhas.slice(inicio, Math.min(fim + 1, inicio + limite)), error: null }
    }
    return { consulta, pedidos }
  }

  it('passa do corte de 1000 linhas lendo em blocos', async () => {
    const { consulta, pedidos } = banco(2500, 1000)
    const { data, error } = await lerTudo(consulta)
    expect(error).toBeNull()
    expect(data).toEqual(numeros(2500))
    expect(pedidos).toEqual([
      [0, 999],
      [1000, 1999],
      [2000, 2999],
    ])
  })

  it('exatamente 1000 linhas: pede mais um bloco, que vem vazio', async () => {
    const { consulta, pedidos } = banco(1000, 1000)
    const { data } = await lerTudo(consulta)
    expect(data).toHaveLength(1000)
    expect(pedidos).toHaveLength(2)
  })

  it('lista vazia: uma consulta só', async () => {
    const { consulta, pedidos } = banco(0, 1000)
    expect((await lerTudo(consulta)).data).toEqual([])
    expect(pedidos).toHaveLength(1)
  })

  it('erro em qualquer bloco: devolve o erro e nenhuma linha', async () => {
    let chamada = 0
    const falha = { message: 'falhou' }
    const { data, error } = await lerTudo(async () => {
      chamada += 1
      return chamada === 1
        ? { data: numeros(1000), error: null }
        : { data: null, error: falha }
    })
    expect(error).toBe(falha)
    expect(data).toEqual([])
  })
})
