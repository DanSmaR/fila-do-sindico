import { paraWhatsApp } from '../lib/celular'
import { supabase } from '../lib/supabase'

export const SENHA_MINIMA = 6 // igual ao minimum_password_length do Supabase

// Devolve a mensagem de erro, ou null se a senha serve.
export function validarSenha(senha: string, confirmacao: string) {
  if (senha.length < SENHA_MINIMA) {
    return `A senha precisa ter pelo menos ${SENHA_MINIMA} caracteres.`
  }
  if (senha !== confirmacao) {
    return 'As senhas não são iguais.'
  }
  return null
}

type DadosCadastro = Record<string, string> & { celular: string }
type ResultadoCadastro = { erro: string | null; comSessao: boolean; erroCelular?: string }

const MENSAGEM_CELULAR_DUPLICADO = 'Já existe um morador cadastrado com este celular neste condomínio.'

// dados: campos lidos pelo trigger handle_new_user (ver supabase/AGENTS.md).
export async function criarConta(
  email: string,
  senha: string,
  dados: DadosCadastro,
): Promise<ResultadoCadastro> {
  const celular = paraWhatsApp(dados.celular)
  if (!celular) {
    const mensagem = dados.celular.trim()
      ? 'Informe o celular com DDD e 9 dígitos.'
      : 'Informe o celular com DDD.'
    return { erro: mensagem, erroCelular: mensagem, comSessao: false }
  }

  if (dados.tipo_cadastro === 'morador') {
    const { data: disponivel, error } = await supabase.rpc('celular_morador_disponivel', {
      p_condominio_id: dados.condominio_id,
      p_celular: celular,
    })
    if (error) {
      console.error('Erro ao verificar o celular do morador', error)
      if (error.code === '22023') {
        const mensagem = 'Celular inválido: informe DDD e número de celular válido.'
        if (error.message === mensagem) {
          return { erro: mensagem, erroCelular: mensagem, comSessao: false }
        }
        return { erro: 'O condomínio informado não aceita novos cadastros.', comSessao: false }
      }
      return { erro: 'Não foi possível verificar o celular. Tente de novo.', comSessao: false }
    }
    if (disponivel === false) {
      return {
        erro: MENSAGEM_CELULAR_DUPLICADO,
        erroCelular: MENSAGEM_CELULAR_DUPLICADO,
        comSessao: false,
      }
    }
    if (disponivel !== true) {
      return { erro: 'Não foi possível verificar o celular. Tente de novo.', comSessao: false }
    }
  }

  const { data, error } = await supabase.auth.signUp({
    email,
    password: senha,
    options: { data: { ...dados, celular } },
  })

  if (error) {
    console.error('Erro ao criar a conta', error)
    // O Auth pode ocultar a mensagem do trigger. Só sinalize duplicidade quando ela vier explícita.
    if (error.message.includes(MENSAGEM_CELULAR_DUPLICADO)) {
      return {
        erro: MENSAGEM_CELULAR_DUPLICADO,
        erroCelular: MENSAGEM_CELULAR_DUPLICADO,
        comSessao: false,
      }
    }
    return {
      erro: 'Não foi possível criar a conta. Confira os dados e tente de novo.',
      comSessao: false,
    }
  }
  // Sem sessão: a confirmação de e-mail está ligada (produção).
  return { erro: null, comSessao: data.session !== null }
}
