import { describe, expect, it, vi } from 'vitest'
import {
  caminhoDaLista,
  caminhoDaTarefa,
  idDeDelegacaoValido,
  quantasOutras,
  textoDoAviso,
  type TarefaAberta,
} from './tarefasAbertas'

// O módulo importa o cliente do Supabase, que exige as variáveis de ambiente; o teste não usa o banco.
vi.mock('./supabase', () => ({ supabase: { rpc: vi.fn() } }))

const TOKEN = 'AbCdEfGhIjKlMnOpQrStUvWxYz0123456789-_AbCdE'

function tarefa(id: string, eh_esta = false): TarefaAberta {
  return {
    delegacao_id: id,
    eh_esta,
    nome_condominio: 'Edifício Jacarandá',
    titulo: 'Vazamento na garagem',
    urgencia: 'alta',
    local: 'Garagem, vaga 14',
    delegada_em: '2026-12-06T10:00:00Z',
  }
}

describe('quantasOutras', () => {
  it('não conta a tarefa que está na tela', () => {
    expect(quantasOutras([tarefa('a'), tarefa('b', true), tarefa('c')])).toBe(2)
  })

  it('conta todas depois de concluir a da tela', () => {
    expect(quantasOutras([tarefa('a'), tarefa('c')])).toBe(2)
  })

  it('zero quando só sobrou a da tela', () => {
    expect(quantasOutras([tarefa('b', true)])).toBe(0)
  })
})

describe('textoDoAviso', () => {
  it('singular com uma tarefa', () => {
    expect(textoDoAviso(1)).toBe('Você tem mais 1 tarefa aberta')
  })

  it('plural com mais de uma', () => {
    expect(textoDoAviso(2)).toBe('Você tem mais 2 tarefas abertas')
  })
})

describe('caminhos', () => {
  it('a lista fica no link da tarefa', () => {
    expect(caminhoDaLista(TOKEN)).toBe(`/tarefa/${TOKEN}/abertas`)
  })

  it('a tarefa do próprio link abre no endereço de sempre', () => {
    expect(caminhoDaTarefa(TOKEN, tarefa('b', true), true)).toBe(`/tarefa/${TOKEN}`)
  })

  it('outra tarefa abre pela lista, com o id da delegação', () => {
    const id = '6f1c2d3e-4a5b-4c6d-8e7f-90a1b2c3d4e5'
    expect(caminhoDaTarefa(TOKEN, tarefa(id), false)).toBe(`/tarefa/${TOKEN}/abertas/${id}`)
  })
})

describe('idDeDelegacaoValido', () => {
  it('aceita uuid', () => {
    expect(idDeDelegacaoValido('6f1c2d3e-4a5b-4c6d-8e7f-90a1b2c3d4e5')).toBe(true)
  })

  it('recusa texto qualquer', () => {
    expect(idDeDelegacaoValido('abertas')).toBe(false)
    expect(idDeDelegacaoValido("1' or 1=1")).toBe(false)
  })
})
