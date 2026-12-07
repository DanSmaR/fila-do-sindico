import { supabase } from './supabase'
import type { Urgencia } from './prioridade'

// Tarefas abertas do funcionário (SQUAD1-131). O acesso vem do link de uma tarefa dele: a função
// tarefas_abertas_do_link devolve as tarefas abertas do mesmo funcionário no mesmo condomínio, já
// na ordem da regra 5. As outras tarefas abrem pelo id da delegação, sempre com o token do link.

export type TarefaAberta = {
  delegacao_id: string
  // A tarefa aberta na tela (a do link, ou a escolhida na lista).
  eh_esta: boolean
  nome_condominio: string
  titulo: string
  urgencia: Urgencia | null
  local: string | null
  delegada_em: string
}

export type ResultadoTarefasAbertas =
  | { tipo: 'ok'; lista: TarefaAberta[] }
  // Funcionário desativado (regra 9): a página mostra o aviso no lugar da lista.
  | { tipo: 'encerrado'; mensagem: string }
  | { tipo: 'erro' }

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

export function idDeDelegacaoValido(id: string) {
  return UUID.test(id)
}

export async function buscarTarefasAbertas(
  token: string,
  delegacaoId?: string,
): Promise<ResultadoTarefasAbertas> {
  const { data, error } = await supabase.rpc('tarefas_abertas_do_link', {
    p_token: token,
    p_delegacao_id: delegacaoId ?? null,
  })
  if (error) {
    if (error.code === '42501') return { tipo: 'encerrado', mensagem: error.message }
    console.error('Erro ao carregar as tarefas abertas', error)
    return { tipo: 'erro' }
  }
  return { tipo: 'ok', lista: data as TarefaAberta[] }
}

// Quantas tarefas abertas além da que está na tela.
export function quantasOutras(lista: TarefaAberta[]) {
  return lista.filter((tarefa) => !tarefa.eh_esta).length
}

export function textoDoAviso(outras: number) {
  return outras === 1
    ? 'Você tem mais 1 tarefa aberta'
    : `Você tem mais ${outras} tarefas abertas`
}

export function caminhoDaLista(token: string) {
  return `/tarefa/${encodeURIComponent(token)}/abertas`
}

// A tarefa do próprio link abre no endereço de sempre; as outras, pela lista.
export function caminhoDaTarefa(token: string, tarefa: TarefaAberta, ehDoLink: boolean) {
  if (ehDoLink) return `/tarefa/${encodeURIComponent(token)}`
  return `${caminhoDaLista(token)}/${tarefa.delegacao_id}`
}
