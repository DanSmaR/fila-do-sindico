// Sugestão de funcionário nos cards e na delegação (SQUAD1-120 / SQUAD1-121, história SQUAD1-99).
// Regras em docs/decisoes/2026-12-01-squad1-110-sugestao-de-funcionario.md:
// vale só a linha mais recente de cada ocorrência em sugestoes_funcionario; se o funcionário
// foi desativado, não há sugestão (as anteriores não voltam a valer).

export type SugestaoLinha = {
  id: string
  ocorrencia_id: string
  funcionario_id: string | null
  motivo: string
  created_at: string
  funcionarios: {
    id: string
    nome: string
    funcao: string
    celular: string
    ativo: boolean
  } | null
}

export type FuncionarioSugerido = {
  id: string
  nome: string
  primeiroNome: string
  funcao: string
  celular: string
}

export type SugestaoDaOcorrencia =
  | {
      tipo: 'sugerido'
      sugestaoId: string
      motivo: string
      funcionario: FuncionarioSugerido
    }
  | {
      tipo: 'sem_sugestao'
      sugestaoId: string
      motivo: string
      funcionarioDesativado: boolean
    }

export type ResponsavelGestorLinha = {
  ocorrencia_id: string
  gestor_id: string
  profiles: { nome: string } | null
}

export type ResponsavelGestor = {
  gestorId: string
  nome: string
}

export function primeiroNome(nome: string): string {
  return nome.trim().split(/\s+/)[0] ?? ''
}

export function rotuloFuncao(funcao: string): string {
  return funcao.trim().toLocaleLowerCase('pt-BR')
}

// Extrai os microssegundos da parte fracionária ISO para desempatar horários dentro do mesmo
// milissegundo, seguindo a mesma ordem de private.sugestao_valida (created_at desc, id desc).
function fracaoMicrossegundos(iso: string): number {
  const match = /\.(\d+)/.exec(iso)
  if (!match) return 0
  return Number(match[1].slice(0, 6).padEnd(6, '0'))
}

function compararTextoAscii(a: string, b: string): number {
  return a < b ? -1 : a > b ? 1 : 0
}

function compararSugestoes(a: SugestaoLinha, b: SugestaoLinha): number {
  const ta = Date.parse(a.created_at)
  const tb = Date.parse(b.created_at)
  if (!Number.isNaN(ta) && !Number.isNaN(tb)) {
    if (ta !== tb) return ta - tb
    const fa = fracaoMicrossegundos(a.created_at)
    const fb = fracaoMicrossegundos(b.created_at)
    if (fa !== fb) return fa - fb
    return compararTextoAscii(a.id, b.id)
  }
  const porTexto = compararTextoAscii(a.created_at, b.created_at)
  if (porTexto !== 0) return porTexto
  return compararTextoAscii(a.id, b.id)
}

export function sugestoesPorOcorrencia(
  linhas: SugestaoLinha[],
): Record<string, SugestaoDaOcorrencia> {
  const maisRecentes: Record<string, SugestaoLinha> = {}
  for (const linha of linhas) {
    const atual = maisRecentes[linha.ocorrencia_id]
    if (!atual || compararSugestoes(linha, atual) > 0) {
      maisRecentes[linha.ocorrencia_id] = linha
    }
  }

  const mapa: Record<string, SugestaoDaOcorrencia> = {}
  for (const [ocorrenciaId, linha] of Object.entries(maisRecentes)) {
    const func = linha.funcionarios
    if (linha.funcionario_id !== null && func !== null && func.ativo === true) {
      mapa[ocorrenciaId] = {
        tipo: 'sugerido',
        sugestaoId: linha.id,
        motivo: linha.motivo,
        funcionario: {
          id: func.id,
          nome: func.nome,
          primeiroNome: primeiroNome(func.nome),
          funcao: func.funcao,
          celular: func.celular,
        },
      }
    } else {
      mapa[ocorrenciaId] = {
        tipo: 'sem_sugestao',
        sugestaoId: linha.id,
        motivo: linha.motivo,
        funcionarioDesativado: linha.funcionario_id !== null,
      }
    }
  }
  return mapa
}

export function funcionarioSugeridoAtivo(
  funcionarios: { id: string }[],
  sugestao?: SugestaoDaOcorrencia,
): string | null {
  if (sugestao?.tipo !== 'sugerido') return null
  return funcionarios.some((f) => f.id === sugestao.funcionario.id) ? sugestao.funcionario.id : null
}

export function ordenarFuncionariosComSugestao<T extends { id: string }>(
  funcionarios: T[],
  sugestao?: SugestaoDaOcorrencia,
): T[] {
  const sugeridoId = funcionarioSugeridoAtivo(funcionarios, sugestao)
  if (!sugeridoId) return funcionarios
  const indice = funcionarios.findIndex((f) => f.id === sugeridoId)
  if (indice <= 0) return funcionarios
  return [funcionarios[indice], ...funcionarios.slice(0, indice), ...funcionarios.slice(indice + 1)]
}

export function responsaveisGestorPorOcorrencia(
  linhas: ResponsavelGestorLinha[],
): Record<string, ResponsavelGestor> {
  const mapa: Record<string, ResponsavelGestor> = {}
  for (const linha of linhas) {
    mapa[linha.ocorrencia_id] = {
      gestorId: linha.gestor_id,
      nome: linha.profiles?.nome ?? 'Gestor',
    }
  }
  return mapa
}

function mensagemDeErroRpc(error: { code?: string; message: string }, padrao: string): string {
  if (
    (error.code === '22023' || error.code === '42501') &&
    !error.message.startsWith('permission denied')
  ) {
    return error.message
  }
  return padrao
}

// Mensagens que a própria função delegar_ocorrencia escreve para o usuário.
export function mensagemDeErroDelegacao(error: { code?: string; message: string }): string {
  return mensagemDeErroRpc(error, 'Não foi possível delegar a ocorrência. Tente de novo.')
}

// Mensagens que a própria função assumir_ocorrencia escreve para o usuário.
export function mensagemDeErroAssumir(error: { code?: string; message: string }): string {
  return mensagemDeErroRpc(error, 'Não foi possível assumir a ocorrência. Tente de novo.')
}
