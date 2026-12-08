import { beforeEach, describe, expect, it, vi } from 'vitest'
import { supabase } from '../lib/supabase'
import { criarConta } from './cadastro'

vi.mock('../lib/supabase', () => ({
  supabase: { rpc: vi.fn(), auth: { signUp: vi.fn() } },
}))

const dadosMorador = {
  nome: 'Pessoa de teste',
  tipo_cadastro: 'morador',
  condominio_id: 'condominio-teste',
  unidade: '101',
  celular: '(11) 99999-8888',
}

describe('criarConta', () => {
  beforeEach(() => vi.resetAllMocks())

  it('mostra o aviso específico e não chama o signUp quando o celular está em uso', async () => {
    vi.mocked(supabase.rpc).mockResolvedValue({
      data: false,
      error: null,
      count: null,
      status: 200,
      statusText: 'OK',
      success: true,
    })

    const resultado = await criarConta('morador@example.test', 'senha-teste', dadosMorador)

    expect(supabase.rpc).toHaveBeenCalledWith('celular_morador_disponivel', {
      p_condominio_id: dadosMorador.condominio_id,
      p_celular: '5511999998888',
    })
    expect(resultado.erroCelular).toBe(
      'Já existe um morador cadastrado com este celular neste condomínio.',
    )
    expect(supabase.auth.signUp).not.toHaveBeenCalled()
  })

  it('envia o celular normalizado quando a RPC confirma a disponibilidade', async () => {
    vi.mocked(supabase.rpc).mockResolvedValue({
      data: true,
      error: null,
      count: null,
      status: 200,
      statusText: 'OK',
      success: true,
    })
    vi.mocked(supabase.auth.signUp).mockResolvedValue({
      data: { user: null, session: null },
      error: null,
    })

    const resultado = await criarConta('morador@example.test', 'senha-teste', dadosMorador)

    expect(resultado.erro).toBeNull()
    expect(supabase.auth.signUp).toHaveBeenCalledWith({
      email: 'morador@example.test',
      password: 'senha-teste',
      options: { data: { ...dadosMorador, celular: '5511999998888' } },
    })
  })
})
