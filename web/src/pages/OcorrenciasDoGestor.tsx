import {
  Clock,
  Layers,
  MessageSquareText,
  Repeat,
  Send,
  User,
  UserCheck,
  X,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useAuth } from '../auth/AuthProvider'
import { escolherPrincipal, motivoParaNaoSelecionar, relatosPorPrincipal } from '../lib/agrupamento'
import { filtrarFila, TODOS } from '../lib/filtroFila'
import { ROTULO_URGENCIA, URGENCIAS, type Urgencia } from '../lib/prioridade'
import {
  mensagemDeErroDelegacao,
  responsaveisGestorPorOcorrencia,
  rotuloFuncao,
  sugestoesPorOcorrencia,
  type FuncionarioSugerido,
  type ResponsavelGestor,
  type ResponsavelGestorLinha,
  type SugestaoDaOcorrencia,
  type SugestaoLinha,
} from '../lib/sugestaoFuncionario'
import { supabase } from '../lib/supabase'
import { dataCompleta, tempoRelativo } from '../lib/tempo'
import { tituloDaOcorrencia } from '../lib/tituloDaOcorrencia'
import { linkDaTarefa, linkDoWhatsApp, mensagemDaTarefa } from '../lib/whatsapp'
import { DelegarOcorrencia } from './DelegarOcorrencia'
import { JanelaOcorrencia } from './JanelaOcorrencia'
import {
  EtiquetaPrioridade,
  MotivoPrioridade,
  SeletorPrioridade,
  type DecisaoPrioridade,
} from './PrioridadeNoCard'
import './OcorrenciasDoGestor.css'

// Bloco do painel do gestor: ocorrências de todos os seus condomínios (SQUAD1-29).

type Status = 'novo' | 'em_andamento' | 'delegado' | 'concluido'

type Ocorrencia = {
  id: string
  condominio_id: string
  local: string | null
  descricao: string
  titulo_curto?: string | null
  status: Status
  urgencia_atual: Urgencia | null
  created_at: string
  condominio_nome: string | null
  registrado_por_nome: string | null
  concluido_em: string | null
}

// Delegação de cada ocorrência (SQUAD1-78): quem é o responsável agora e, depois da
// conclusão pelo link, o comentário do funcionário. Só o gestor lê delegacoes (RLS).
type Delegacao = {
  ocorrencia_id: string
  funcionario_id: string
  situacao: 'ativa' | 'concluida'
  comentario: string | null
  concluida_em: string | null
  funcionarios: { nome: string } | null
}

type InfoDelegacao = {
  ativa?: { funcionarioId: string; nome: string }
  concluida?: { nome: string; comentario: string | null; concluidaEm: string }
}

type Conclusao = {
  ocorrencia_id: string
  created_at: string
  profiles: { nome: string } | null
}

function buscarDelegacoes() {
  return supabase
    .from('delegacoes')
    .select('ocorrencia_id, funcionario_id, situacao, comentario, concluida_em, funcionarios(nome)')
    .in('situacao', ['ativa', 'concluida'])
    .returns<Delegacao[]>()
}

// Quando cada ocorrência foi concluída, pelo histórico de status. Serve para não mostrar o
// comentário de uma conclusão antiga, se a ocorrência foi reaberta e o gestor concluiu de novo.
function buscarConclusoes() {
  return supabase
    .from('historico_status')
    .select('ocorrencia_id, created_at, profiles(nome)')
    .eq('status_novo', 'concluido')
    .returns<Conclusao[]>()
}

// Sugestões de funcionário gravadas pela IA para ocorrências em Novo (SQUAD1-110 / SQUAD1-120).
function buscarSugestoes() {
  return supabase
    .from('sugestoes_funcionario')
    .select(
      'id, ocorrencia_id, funcionario_id, motivo, created_at, funcionarios(id, nome, funcao, celular, ativo)',
    )
    .returns<SugestaoLinha[]>()
}

// Síndico responsável ("Eu cuido") em Em andamento e Concluído (SQUAD1-110 / SQUAD1-121).
function buscarResponsaveisGestor() {
  return supabase
    .from('responsaveis_gestor')
    .select('ocorrencia_id, gestor_id, profiles(nome)')
    .returns<ResponsavelGestorLinha[]>()
}

// Uma ocorrência tem no máximo uma delegação ativa. O comentário só vale se a conclusão mais
// recente da ocorrência foi a do funcionário pelo link: concluir_tarefa grava a delegação e o
// histórico na mesma transação, com o mesmo horário.
function porOcorrencia(lista: Delegacao[], conclusoes: Conclusao[]): Record<string, InfoDelegacao> {
  const ultimaConclusao: Record<string, number> = {}
  for (const c of conclusoes) {
    const t = Date.parse(c.created_at)
    if (!(t <= ultimaConclusao[c.ocorrencia_id])) ultimaConclusao[c.ocorrencia_id] = t
  }
  const mapa: Record<string, InfoDelegacao> = {}
  for (const d of lista) {
    const info = (mapa[d.ocorrencia_id] ??= {})
    const nome = d.funcionarios?.nome ?? 'Funcionário'
    if (d.situacao === 'ativa') {
      info.ativa = { funcionarioId: d.funcionario_id, nome }
    } else if (
      d.concluida_em &&
      Date.parse(d.concluida_em) >= (ultimaConclusao[d.ocorrencia_id] ?? 0) &&
      (!info.concluida || d.concluida_em > info.concluida.concluidaEm)
    ) {
      info.concluida = { nome, comentario: d.comentario, concluidaEm: d.concluida_em }
    }
  }
  return mapa
}

// O comentário aparece em até 3 linhas; o "Ver tudo" só aparece quando ele pode passar disso.
// A conta é aproximada (cerca de 40 caracteres por linha num card de celular).
function comentarioLongo(comentario: string | null): boolean {
  if (!comentario) return false
  return comentario.length > 120 || comentario.split('\n').length > 3
}

// Nomes das colunas da US 1 (SQUAD1-61), também no seletor do card. O morador continua vendo
// os da SQUAD1-5 (Pendente, Em análise, Resolvido) na página dele.
const ROTULO_STATUS: Record<Status, string> = {
  novo: 'Novo',
  em_andamento: 'Em andamento',
  delegado: 'Delegado',
  concluido: 'Concluído',
}

// Ordem das colunas no quadro.
const COLUNAS: Status[] = ['novo', 'em_andamento', 'delegado', 'concluido']

// Novo, Em andamento e Delegado: mais urgentes primeiro; a ocorrência que a IA ainda não
// classificou vem depois das classificadas. Empate: a mais antiga primeiro.
// Concluído: as concluídas mais recentemente primeiro (decisão da Riane, docs/decisoes/2026-11-24-squad1-61-quadro-em-colunas.md).
const PESO_URGENCIA: Record<Urgencia, number> = { urgente: 0, alta: 1, normal: 2, baixa: 3 }

function ordemNaColuna(a: Ocorrencia, b: Ocorrencia): number {
  if (a.status === 'concluido') {
    // concluido_em sempre vem preenchido numa concluída; o '' é só para o tipo.
    return (b.concluido_em ?? '').localeCompare(a.concluido_em ?? '')
  }
  const pa = a.urgencia_atual ? PESO_URGENCIA[a.urgencia_atual] : 4
  const pb = b.urgencia_atual ? PESO_URGENCIA[b.urgencia_atual] : 4
  if (pa !== pb) return pa - pb
  return a.created_at.localeCompare(b.created_at)
}

// "Delegado" só vem pela delegação (botão Delegar), nunca pela troca de status.
const STATUS_ESCOLHIVEIS: Status[] = ['novo', 'em_andamento', 'concluido']

// A função do banco devolve só as ocorrências dos condomínios em que o gestor tem vínculo
// ativo, já das mais novas para as mais antigas. A urgência não vem de .from('ocorrencias'):
// essa coluna é fechada para o morador, e permissão por coluna vale para todo usuário logado.
function buscarOcorrencias() {
  return supabase.rpc('listar_ocorrencias_gestor')
}

// Motivo da prioridade (SQUAD1-64): a frase da IA (classificacoes_ia) e a última decisão do
// gestor (decisoes). O RLS deixa só o gestor ativo do condomínio e o admin lerem as duas.
type Classificacao = { ocorrencia_id: string; justificativa: string | null; created_at: string }
type Decisao = {
  ocorrencia_id: string
  autor_id: string
  justificativa: string | null
  created_at: string
}

function buscarMotivos() {
  return Promise.all([
    supabase
      .from('classificacoes_ia')
      .select('ocorrencia_id, justificativa, created_at')
      .eq('status_processamento', 'sucesso')
      .returns<Classificacao[]>(),
    supabase
      .from('decisoes')
      .select('ocorrencia_id, autor_id, justificativa, created_at')
      .eq('acao', 'definir_prioridade')
      .returns<Decisao[]>(),
  ])
}

// Fica a mais recente de cada ocorrência.
function maisRecentes<T extends { ocorrencia_id: string; created_at: string }>(
  lista: T[],
): Record<string, T> {
  const mapa: Record<string, T> = {}
  for (const item of lista) {
    const atual = mapa[item.ocorrencia_id]
    if (!atual || item.created_at > atual.created_at) mapa[item.ocorrencia_id] = item
  }
  return mapa
}

// Mensagens que a própria função definir_prioridade_ocorrencia escreve para o usuário.
function mensagemDaPrioridade(error: { code?: string; message: string }): string {
  if (
    (error.code === '22023' || error.code === '42501') &&
    !error.message.startsWith('permission denied')
  ) {
    return error.message
  }
  return 'Não foi possível salvar a prioridade. Tente de novo.'
}

// Mensagens que a própria função juntar_ocorrencias escreve para o usuário.
function mensagemDoAgrupamento(error: { code?: string; message: string }): string {
  if (
    (error.code === '22023' || error.code === '42501') &&
    !error.message.startsWith('permission denied')
  ) {
    return error.message
  }
  return 'Não foi possível agrupar as ocorrências. Tente de novo.'
}

// Grupos de ocorrências (SQUAD1-127): uma linha por relato, com a principal. Só o gestor ativo
// do condomínio lê (RLS). A fila já vem sem os relatos; aqui é só para a etiqueta "N relatos".
function buscarGrupos() {
  return supabase
    .from('ocorrencias_agrupadas')
    .select('principal_id')
    .returns<{ principal_id: string }[]>()
}

export function OcorrenciasDoGestor() {
  const [parametros, definirParametros] = useSearchParams()
  const ocorrenciaId = parametros.get('ocorrencia')
  const { session } = useAuth()
  const meuId = session?.user.id
  const [itens, setItens] = useState<Ocorrencia[]>([])
  const [carregando, setCarregando] = useState(true)
  const [erro, setErro] = useState<string | null>(null)
  const [salvandoId, setSalvandoId] = useState<string | null>(null)
  const [erroStatus, setErroStatus] = useState<{ id: string; mensagem: string } | null>(null)
  const [filtroCondominio, setFiltroCondominio] = useState(TODOS)
  // Filtro por prioridade (SQUAD1-103). Como o de condomínio, não é lembrado ao recarregar.
  const [filtroPrioridade, setFiltroPrioridade] = useState<Urgencia | typeof TODOS>(TODOS)
  const [delegando, setDelegando] = useState<{ ocorrencia: Ocorrencia; trocando: boolean } | null>(null)
  const [delegacaoEnviada, setDelegacaoEnviada] = useState<{
    ocorrencia: Ocorrencia
    delegado: { nome: string; whatsapp: string }
  } | null>(null)
  const [delegacoes, setDelegacoes] = useState<Record<string, InfoDelegacao>>({})
  const [responsaveisGestor, setResponsaveisGestor] = useState<Record<string, ResponsavelGestor>>(
    {},
  )
  const [erroDelegacoes, setErroDelegacoes] = useState(false)
  const [conclusoes, setConclusoes] = useState<Conclusao[]>([])
  // Sobe a cada delegação ou troca de status, para recarregar responsáveis e comentários.
  const [versaoDelegacoes, setVersaoDelegacoes] = useState(0)
  const [versaoAtividade, setVersaoAtividade] = useState(0)
  const [sugestoes, setSugestoes] = useState<Record<string, SugestaoDaOcorrencia>>({})
  const [erroSugestoes, setErroSugestoes] = useState(false)
  const [versaoSugestoes, setVersaoSugestoes] = useState(0)
  const [enviandoSugestaoId, setEnviandoSugestaoId] = useState<string | null>(null)
  const [erroEnvio, setErroEnvio] = useState<{ id: string; mensagem: string } | null>(null)
  const [motivosIA, setMotivosIA] = useState<Record<string, string | null>>({})
  const [decisoes, setDecisoes] = useState<Record<string, DecisaoPrioridade>>({})
  const [erroMotivos, setErroMotivos] = useState(false)
  // No celular o quadro mostra uma coluna por vez (DESIGN.md), escolhida nas abas.
  const [colunaAberta, setColunaAberta] = useState<Status>('novo')
  // Comentários do funcionário abertos por inteiro ("Ver tudo"), por ocorrência.
  const [comentariosAbertos, setComentariosAbertos] = useState<Set<string>>(new Set())
  // Seleção para agrupar (SQUAD1-128).
  const [selecionando, setSelecionando] = useState(false)
  const [selecionadas, setSelecionadas] = useState<string[]>([])
  const [agrupando, setAgrupando] = useState(false)
  const [erroAgrupar, setErroAgrupar] = useState<string | null>(null)
  // Grupo recém-criado: aviso com a coluna e card em destaque.
  const [agrupado, setAgrupado] = useState<{ id: string; coluna: Status } | null>(null)
  // Quantos relatos cada principal tem, para a etiqueta "N relatos".
  const [relatos, setRelatos] = useState<Record<string, number>>({})
  // Sobe a cada agrupamento, para recarregar os grupos e os motivos da prioridade.
  const [versaoGrupos, setVersaoGrupos] = useState(0)

  function alternarComentario(id: string) {
    setComentariosAbertos((atuais) => {
      const novos = new Set(atuais)
      if (novos.has(id)) novos.delete(id)
      else novos.add(id)
      return novos
    })
  }

  useEffect(() => {
    // Rede de segurança do gatilho: pede a classificação das ocorrências que ficaram sem
    // prioridade. Não espera: a prioridade aparece no próximo carregamento.
    supabase.rpc('classificar_pendentes').then(({ error }) => {
      if (error) console.error('Erro ao pedir a classificação das pendentes', error)
    })

    buscarOcorrencias().then(({ data, error }) => {
      if (error) {
        console.error('Erro ao carregar as ocorrências', error)
        setErro('Não foi possível carregar as ocorrências.')
      } else {
        // Sem tipos gerados, o supabase-js não sabe o formato que a função devolve.
        setItens(data as Ocorrencia[])
      }
      setCarregando(false)
    })
  }, [])

  useEffect(() => {
    // Ignora a resposta de uma busca antiga, se outra troca já pediu uma nova.
    let ativo = true
    Promise.all([buscarDelegacoes(), buscarConclusoes(), buscarResponsaveisGestor()]).then(
      ([delegacoesLidas, conclusoes, responsaveisLidos]) => {
        if (!ativo) return
        const error = delegacoesLidas.error ?? conclusoes.error ?? responsaveisLidos.error
        if (error) {
          console.error('Erro ao carregar as delegações', error)
          setErroDelegacoes(true)
        } else {
          setErroDelegacoes(false)
          setDelegacoes(porOcorrencia(delegacoesLidas.data ?? [], conclusoes.data ?? []))
          setConclusoes(conclusoes.data ?? [])
          setResponsaveisGestor(responsaveisGestorPorOcorrencia(responsaveisLidos.data ?? []))
        }
      },
    )
    return () => {
      ativo = false
    }
  }, [versaoDelegacoes])

  useEffect(() => {
    let ativo = true
    buscarSugestoes().then(({ data, error }) => {
      if (!ativo) return
      if (error) {
        console.error('Erro ao carregar as sugestões de funcionário', error)
        setErroSugestoes(true)
        return
      }
      setErroSugestoes(false)
      setSugestoes(sugestoesPorOcorrencia(data ?? []))
    })
    return () => {
      ativo = false
    }
  }, [versaoSugestoes])

  // Sem tempo real (decisão da Riane): o motivo da IA chega ao recarregar a página.
  useEffect(() => {
    let ativo = true
    buscarMotivos().then(([classificacoes, decisoesLidas]) => {
      if (!ativo) return
      const error = classificacoes.error ?? decisoesLidas.error
      if (error) {
        console.error('Erro ao carregar os motivos da prioridade', error)
        setErroMotivos(true)
        return
      }
      setErroMotivos(false)
      const ia = maisRecentes(classificacoes.data ?? [])
      setMotivosIA(Object.fromEntries(Object.entries(ia).map(([id, c]) => [id, c.justificativa])))
      const gestor = maisRecentes(decisoesLidas.data ?? [])
      setDecisoes(
        Object.fromEntries(
          Object.entries(gestor).map(([id, d]) => [
            id,
            { autorId: d.autor_id, justificativa: d.justificativa },
          ]),
        ),
      )
    })
    return () => {
      ativo = false
    }
  }, [versaoGrupos])

  useEffect(() => {
    let ativo = true
    buscarGrupos().then(({ data, error }) => {
      if (!ativo) return
      if (error) {
        // Sem a contagem, o card só fica sem a etiqueta "N relatos".
        console.error('Erro ao carregar os grupos de ocorrências', error)
        return
      }
      setRelatos(relatosPorPrincipal(data ?? []))
    })
    return () => {
      ativo = false
    }
  }, [versaoGrupos])

  // Esc sai da seleção (a janela de delegar tem o próprio Esc).
  useEffect(() => {
    if (!selecionando || delegando) return
    function aoTeclar(e: KeyboardEvent) {
      if (e.key !== 'Escape') return
      setSelecionando(false)
      setSelecionadas([])
      setErroAgrupar(null)
    }
    window.addEventListener('keydown', aoTeclar)
    return () => window.removeEventListener('keydown', aoTeclar)
  }, [selecionando, delegando])

  // Depois de agrupar, leva o card do grupo para a tela.
  useEffect(() => {
    if (agrupado) {
      document.getElementById(`cartao-${agrupado.id}`)?.scrollIntoView({ block: 'center' })
    }
  }, [agrupado])

  function iniciarSelecao() {
    setSelecionando(true)
    setSelecionadas([])
    setErroAgrupar(null)
    setAgrupado(null)
  }

  function cancelarSelecao() {
    setSelecionando(false)
    setSelecionadas([])
    setErroAgrupar(null)
  }

  function alternarSelecionada(id: string) {
    setErroAgrupar(null)
    setSelecionadas((atuais) =>
      atuais.includes(id) ? atuais.filter((s) => s !== id) : [...atuais, id],
    )
  }

  async function agrupar() {
    setAgrupando(true)
    setErroAgrupar(null)
    const { data, error } = await supabase.rpc('juntar_ocorrencias', {
      p_ocorrencia_ids: selecionadas,
    })
    if (error) {
      console.error('Erro ao agrupar as ocorrências', error)
      setErroAgrupar(mensagemDoAgrupamento(error))
      setAgrupando(false)
      return
    }
    // O banco devolve a principal. Recarrega a fila: os relatos saem, e a principal pode ter
    // ganhado prioridade.
    const principalId = data as string
    const lista = await buscarOcorrencias()
    if (lista.error) {
      console.error('Erro ao carregar as ocorrências', lista.error)
      setErro('Ocorrências agrupadas, mas não foi possível atualizar o quadro. Recarregue a página.')
    } else {
      const novas = lista.data as Ocorrencia[]
      setItens(novas)
      const coluna = novas.find((o) => o.id === principalId)?.status ?? 'novo'
      setAgrupado({ id: principalId, coluna })
      setColunaAberta(coluna)
    }
    setSelecionando(false)
    setSelecionadas([])
    setAgrupando(false)
    setVersaoGrupos((v) => v + 1)
    // Ao agrupar, a delegação de um relato é revogada.
    setVersaoDelegacoes((v) => v + 1)
  }

  async function definirPrioridade(
    id: string,
    urgencia: Urgencia,
    justificativa: string | null,
  ): Promise<string | null> {
    const { error } = await supabase.rpc('definir_prioridade_ocorrencia', {
      p_ocorrencia_id: id,
      p_urgencia: urgencia,
      p_justificativa: justificativa,
    })
    if (error) {
      console.error('Erro ao definir a prioridade', error)
      return mensagemDaPrioridade(error)
    }
    // A escolha do gestor fica no lugar da sugestão da IA, e o card muda de lugar na coluna.
    setItens((atuais) => atuais.map((o) => (o.id === id ? { ...o, urgencia_atual: urgencia } : o)))
    if (meuId) {
      setDecisoes((atuais) => ({ ...atuais, [id]: { autorId: meuId, justificativa } }))
    }
    setVersaoAtividade((v) => v + 1)
    return null
  }

  async function alterarStatus(id: string, status: Status) {
    setErroStatus(null)
    setSalvandoId(id)
    const { error } = await supabase.rpc('alterar_status_ocorrencia', {
      p_ocorrencia_id: id,
      p_status: status,
    })
    if (error) {
      console.error('Erro ao alterar o status', error)
      setErroStatus({ id, mensagem: 'Não foi possível alterar o status. Tente de novo.' })
    } else {
      // concluido_em acompanha o banco: preenchido ao concluir, limpo ao reabrir. A hora local
      // basta para pôr o card no topo de Concluído; ao recarregar, vale a do banco.
      const concluidoEm = status === 'concluido' ? new Date().toISOString() : null
      setItens((atuais) =>
        atuais.map((o) => (o.id === id ? { ...o, status, concluido_em: concluidoEm } : o)),
      )
      setErroEnvio((atual) => (atual?.id === id ? null : atual))
      // Trocar o status revoga o link ativo ("assumir de volta").
      setVersaoDelegacoes((v) => v + 1)
      setVersaoAtividade((v) => v + 1)
    }
    setSalvandoId(null)
  }

  async function tirarDoGrupo(id: string) {
    const { error } = await supabase.rpc('tirar_do_grupo', { p_ocorrencia_id: id })
    if (error) {
      console.error('Erro ao tirar o relato do grupo', error)
      return 'Não foi possível tirar o relato do grupo. Atualize o quadro e tente de novo.'
    }

    const { data, error: erroFila } = await buscarOcorrencias()
    if (erroFila) {
      console.error('Erro ao atualizar a fila após tirar o relato do grupo', erroFila)
      setErro('O relato saiu do grupo. Recarregue a página para atualizar o quadro.')
    } else {
      setItens(data as Ocorrencia[])
    }
    setVersaoAtividade((v) => v + 1)
    return null
  }

  async function enviarParaSugerido(ocorrencia: Ocorrencia, funcionario: FuncionarioSugerido) {
    if (enviandoSugestaoId !== null) return
    setErroEnvio(null)
    setEnviandoSugestaoId(ocorrencia.id)
    const { data: token, error } = await supabase.rpc('delegar_ocorrencia', {
      p_ocorrencia_id: ocorrencia.id,
      p_funcionario_id: funcionario.id,
    })
    setEnviandoSugestaoId(null)

    if (error || typeof token !== 'string' || !token) {
      console.error('Erro ao delegar a ocorrência para o sugerido', error)
      setErroEnvio({
        id: ocorrencia.id,
        mensagem: error
          ? mensagemDeErroDelegacao(error)
          : 'Não foi possível delegar a ocorrência. Tente de novo.',
      })
      setVersaoSugestoes((v) => v + 1)
      return
    }

    const texto = mensagemDaTarefa({
      nomeFuncionario: funcionario.nome,
      nomeCondominio: ocorrencia.condominio_nome ?? '',
      local: ocorrencia.local,
      descricao: ocorrencia.descricao,
      link: linkDaTarefa(token),
    })
    const whatsapp = linkDoWhatsApp(funcionario.celular, texto)

    setItens((atuais) =>
      atuais.map((o) => (o.id === ocorrencia.id ? { ...o, status: 'delegado' } : o)),
    )
    setVersaoDelegacoes((v) => v + 1)
    setDelegacaoEnviada({
      ocorrencia,
      delegado: { nome: funcionario.nome, whatsapp },
    })
  }

  // Filtro por condomínio (SQUAD1-31): só de interface, sobre o que o banco já devolveu.
  // O padrão é ver todos os condomínios juntos.
  const condominios = [
    ...new Map(itens.map((o) => [o.condominio_id, o.condominio_nome ?? 'Condomínio'])),
  ].sort(([, a], [, b]) => a.localeCompare(b, 'pt-BR'))

  const visiveis = filtrarFila(itens, filtroCondominio, filtroPrioridade)

  const totalCondominios = new Set(visiveis.map((o) => o.condominio_id)).size

  const porColuna = Object.fromEntries(
    COLUNAS.map((s) => [s, visiveis.filter((o) => o.status === s).sort(ordemNaColuna)]),
  ) as Record<Status, Ocorrencia[]>

  // A seleção vale para todas as ocorrências, mesmo as escondidas pelos filtros.
  const ocorrenciasSelecionadas = itens.filter((o) => selecionadas.includes(o.id))
  const principal = escolherPrincipal(ocorrenciasSelecionadas)

  function parametrosDaOcorrencia(id: string | null) {
    const novos = new URLSearchParams(parametros)
    if (id) novos.set('ocorrencia', id)
    else novos.delete('ocorrencia')
    return novos
  }

  const aberta = itens.find((o) => o.id === ocorrenciaId)
  const conclusao = conclusoes
    .filter((item) => item.ocorrencia_id === aberta?.id)
    .reduce<Conclusao | undefined>(
      (ultima, item) => !ultima || Date.parse(item.created_at) > Date.parse(ultima.created_at)
        ? item
        : ultima,
      undefined,
    )

  function cartao(o: Ocorrencia) {
    const concluida = delegacoes[o.id]?.concluida
    const destino = parametrosDaOcorrencia(o.id)
    const marcada = selecionadas.includes(o.id)
    const motivoBloqueio = marcada ? null : motivoParaNaoSelecionar(o, ocorrenciasSelecionadas)
    const classes = ['cartao', 'quadro-cartao']
    if (o.status === 'concluido') classes.push('cartao-apagado')
    if (marcada) classes.push('quadro-cartao-selecionado')
    if (agrupado?.id === o.id) classes.push('quadro-cartao-destaque')
    const responsavelGestor = responsaveisGestor[o.id]
    const sugestao = o.status === 'novo' ? sugestoes[o.id] : undefined
    const funcaoSugerida =
      sugestao?.tipo === 'sugerido' ? rotuloFuncao(sugestao.funcionario.funcao) : ''
    return (
      <li
        key={o.id}
        id={`cartao-${o.id}`}
        className={classes.join(' ')}
        onClick={(evento) => {
          if (!(evento.target instanceof Element)) return
          if (evento.target.closest('a, button, label, select, textarea, input, summary')) return
          if (window.getSelection()?.toString()) return
          definirParametros(destino)
        }}
      >
        {selecionando && (
          <label
            className={motivoBloqueio ? 'quadro-selecao quadro-selecao-bloqueada' : 'quadro-selecao'}
          >
            <input
              type="checkbox"
              checked={marcada}
              disabled={motivoBloqueio !== null || agrupando}
              aria-describedby={`descricao-${o.id}`}
              onChange={() => alternarSelecionada(o.id)}
            />
            <span>{motivoBloqueio ?? (marcada ? 'Selecionada' : 'Selecionar')}</span>
          </label>
        )}
        <div className="quadro-etiquetas">
          {/* A concluída que a IA não classificou fica sem etiqueta (decisão da Riane) */}
          {!(o.status === 'concluido' && !o.urgencia_atual) && (
            <EtiquetaPrioridade urgencia={o.urgencia_atual} />
          )}
          {relatos[o.id] && (
            <span className="quadro-relatos">
              <Layers size={12} aria-hidden />
              {relatos[o.id]} relatos
            </span>
          )}
        </div>
        <p className="cartao-meta quadro-onde">
          {o.condominio_nome ?? 'Condomínio'}
          {o.local && ` · ${o.local}`}
        </p>
        <p id={`descricao-${o.id}`} className="cartao-titulo quadro-descricao">
          <Link className="quadro-link-ocorrencia" to={{ search: destino.toString() }}>
            {tituloDaOcorrencia(o)}
          </Link>
        </p>
        <p className="cartao-meta quadro-rodape">
          <span className="quadro-info">
            <User size={14} aria-hidden />
            {o.registrado_por_nome ?? 'Pessoa não identificada'}
          </span>
          <span aria-hidden>·</span>
          <span className="quadro-info">
            <Clock size={14} aria-hidden />
            <time dateTime={o.created_at} title={dataCompleta(o.created_at)}>
              {tempoRelativo(o.created_at)}
            </time>
          </span>
        </p>
        <MotivoPrioridade
          urgencia={o.urgencia_atual}
          motivoIA={motivosIA[o.id] ?? null}
          decisao={decisoes[o.id]}
          meuId={meuId}
        />
        <SeletorPrioridade
          ocorrenciaId={o.id}
          concluida={o.status === 'concluido'}
          urgencia={o.urgencia_atual}
          decisao={decisoes[o.id]}
          aoDefinir={(urgencia, justificativa) => definirPrioridade(o.id, urgencia, justificativa)}
        />
        <div className="quadro-status">
          <label htmlFor={`status-${o.id}`} className="cartao-meta">Status</label>
          <select
            id={`status-${o.id}`}
            value={o.status}
            aria-describedby={
              o.status === 'delegado'
                ? `descricao-${o.id} aviso-status-${o.id}`
                : `descricao-${o.id}`
            }
            disabled={salvandoId === o.id}
            onChange={(e) => alterarStatus(o.id, e.target.value as Status)}
          >
            {/* Delegado aparece só na ocorrência já delegada, e não dá para escolher */}
            {o.status === 'delegado' && (
              <option value="delegado" disabled>
                {ROTULO_STATUS.delegado}
              </option>
            )}
            {STATUS_ESCOLHIVEIS.map((s) => (
              <option key={s} value={s}>
                {ROTULO_STATUS[s]}
              </option>
            ))}
          </select>
        </div>
        {o.status === 'delegado' && (
          <>
            <p className="cartao-meta quadro-info quadro-responsavel">
              <UserCheck size={14} aria-hidden />
              Responsável:{' '}
              {delegacoes[o.id]?.ativa?.nome ?? (erroDelegacoes ? 'não carregado' : '…')}
            </p>
            {/* Trocar o status revoga o link na hora ("assumir de volta"): avisa antes */}
            <p id={`aviso-status-${o.id}`} className="campo-ajuda quadro-aviso-status">
              Mudar o status tira a tarefa do funcionário, e o link dele deixa de funcionar.
            </p>
            <button
              type="button"
              className="botao quadro-delegar"
              aria-describedby={`descricao-${o.id}`}
              onClick={(evento) => {
                evento.stopPropagation()
                setDelegando({ ocorrencia: o, trocando: true })
              }}
            >
              <Repeat size={16} aria-hidden /> Trocar responsável
            </button>
          </>
        )}
        {o.status === 'em_andamento' && responsavelGestor && (
          <p className="cartao-meta quadro-info quadro-responsavel">
            <UserCheck size={14} aria-hidden />
            Responsável: {responsavelGestor.gestorId === meuId ? 'você' : responsavelGestor.nome}
          </p>
        )}
        {o.status === 'concluido' && !concluida && responsavelGestor && (
          <p className="cartao-meta quadro-info quadro-responsavel">
            <UserCheck size={14} aria-hidden />
            Responsável: {responsavelGestor.gestorId === meuId ? 'você' : responsavelGestor.nome}
          </p>
        )}
        {o.status === 'concluido' && concluida && (
          <div className="quadro-comentario">
            <p className="cartao-meta quadro-info">
              <MessageSquareText size={14} aria-hidden />
              Concluída por {concluida.nome}
            </p>
            <p
              id={`comentario-${o.id}`}
              className={
                comentariosAbertos.has(o.id)
                  ? 'quadro-comentario-texto quadro-comentario-aberto'
                  : 'quadro-comentario-texto'
              }
            >
              {concluida.comentario ?? 'Sem comentário.'}
            </p>
            {comentarioLongo(concluida.comentario) && (
              <button
                type="button"
                className="quadro-acao-texto"
                aria-expanded={comentariosAbertos.has(o.id)}
                aria-controls={`comentario-${o.id}`}
                onClick={() => alternarComentario(o.id)}
              >
                {comentariosAbertos.has(o.id) ? 'Ver menos' : 'Ver tudo'}
              </button>
            )}
          </div>
        )}
        {(o.status === 'novo' || o.status === 'em_andamento') && (
          <button
            type="button"
            className="botao quadro-delegar"
            aria-describedby={`descricao-${o.id}`}
            onClick={(evento) => {
              evento.stopPropagation()
              setDelegando({ ocorrencia: o, trocando: false })
            }}
          >
            <Send size={16} aria-hidden /> Delegar
          </button>
        )}
        {sugestao?.tipo === 'sugerido' && (
          <div className="quadro-sugestao">
            <p className="quadro-sugestao-texto">
              → <strong className="quadro-sugestao-nome">{sugestao.funcionario.primeiroNome}</strong>
              {funcaoSugerida && ` (${funcaoSugerida})`}
            </p>
            <button
              type="button"
              className="botao botao-principal quadro-sugestao-enviar"
              aria-label={`Enviar para ${sugestao.funcionario.primeiroNome}`}
              aria-describedby={`descricao-${o.id}`}
              disabled={enviandoSugestaoId !== null}
              onClick={(evento) => {
                evento.stopPropagation()
                void enviarParaSugerido(o, sugestao.funcionario)
              }}
            >
              {enviandoSugestaoId === o.id ? 'Enviando…' : 'Enviar'}
            </button>
          </div>
        )}
        {sugestao?.tipo === 'sem_sugestao' && (
          <div className="quadro-sugestao">
            <p className="quadro-sugestao-texto">Sem sugestão de funcionário</p>
          </div>
        )}
        {o.status === 'novo' && erroEnvio?.id === o.id && (
          <p role="alert" className="campo-erro">
            {erroEnvio.mensagem}
          </p>
        )}
        {erroStatus?.id === o.id && (
          <p role="alert" className="campo-erro">
            {erroStatus.mensagem}
          </p>
        )}
      </li>
    )
  }

  return (
    <section aria-labelledby="titulo-ocorrencias">
      <h2 id="titulo-ocorrencias">Ocorrências</h2>

      {carregando && <p className="estado-vazio">Carregando…</p>}

      {erro && (
        <p role="alert" className="aviso aviso-erro">
          {erro}
        </p>
      )}

      {!carregando && !erro && itens.length === 0 && (
        <p className="estado-vazio">
          Nenhuma ocorrência registrada nos seus condomínios até agora.
        </p>
      )}

      {!carregando && !erro && itens.length > 0 && (
        <>
          <p className="subtitulo quadro-resumo">
            {visiveis.length} {visiveis.length === 1 ? 'ocorrência' : 'ocorrências'} em{' '}
            {totalCondominios} {totalCondominios === 1 ? 'condomínio' : 'condomínios'}
          </p>
          <div className="quadro-filtros">
            {condominios.length > 1 && (
              <label className="quadro-filtro">
                <span className="cartao-meta">Mostrar</span>
                <select
                  value={filtroCondominio}
                  onChange={(e) => setFiltroCondominio(e.target.value)}
                >
                  <option value={TODOS}>Todos os condomínios</option>
                  {condominios.map(([id, nome]) => (
                    <option key={id} value={id}>
                      {nome}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label className="quadro-filtro">
              <span className="cartao-meta">Prioridade</span>
              <select
                value={filtroPrioridade}
                onChange={(e) => setFiltroPrioridade(e.target.value as Urgencia | typeof TODOS)}
              >
                <option value={TODOS}>Todas as prioridades</option>
                {URGENCIAS.map((u) => (
                  <option key={u} value={u}>
                    {ROTULO_URGENCIA[u]}
                  </option>
                ))}
              </select>
            </label>
            {selecionando ? (
              <button type="button" className="botao" onClick={cancelarSelecao}>
                <X size={16} aria-hidden /> Cancelar seleção
              </button>
            ) : (
              <button type="button" className="botao" onClick={iniciarSelecao}>
                <Layers size={16} aria-hidden /> Selecionar para agrupar
              </button>
            )}
          </div>
          {selecionando && (
            <p role="status" className="campo-ajuda quadro-resumo">
              Marque as ocorrências do mesmo problema, no mesmo condomínio. Esc cancela.
            </p>
          )}
          {agrupado && (
            <p role="status" className="aviso aviso-sucesso quadro-resumo">
              Ocorrências agrupadas. O grupo ficou em {ROTULO_STATUS[agrupado.coluna]}.
            </p>
          )}
          {erroMotivos && (
            <p role="alert" className="aviso aviso-erro quadro-resumo">
              Não foi possível carregar os motivos das prioridades.
            </p>
          )}
          {erroDelegacoes && (
            <p role="alert" className="aviso aviso-erro quadro-resumo">
              Não foi possível carregar os responsáveis das tarefas delegadas.
            </p>
          )}
          {erroSugestoes && (
            <p role="alert" className="aviso aviso-erro quadro-resumo">
              Não foi possível carregar as sugestões de funcionário.
            </p>
          )}
          {/* Abas de contagem: só aparecem no celular, onde cabe uma coluna por vez */}
          <div className="opcoes quadro-abas" role="group" aria-label="Coluna do quadro">
            {COLUNAS.map((s) => (
              <button
                key={s}
                type="button"
                className="botao"
                aria-pressed={colunaAberta === s}
                onClick={() => setColunaAberta(s)}
              >
                {ROTULO_STATUS[s]} <span className="contador">{porColuna[s].length}</span>
              </button>
            ))}
          </div>
          <div className="quadro-colunas">
            {COLUNAS.map((s) => (
              <section
                key={s}
                aria-labelledby={`coluna-${s}`}
                className={
                  colunaAberta === s ? 'quadro-coluna quadro-coluna-aberta' : 'quadro-coluna'
                }
              >
                <h3 id={`coluna-${s}`} className="quadro-coluna-titulo">
                  <span className={`quadro-ponto quadro-ponto-${s}`} aria-hidden />
                  {ROTULO_STATUS[s]} <span className="contador">{porColuna[s].length}</span>
                </h3>
                {porColuna[s].length === 0 ? (
                  <p className="estado-vazio">Nenhuma ocorrência aqui.</p>
                ) : (
                  <ul className="quadro-lista">{porColuna[s].map(cartao)}</ul>
                )}
              </section>
            ))}
          </div>
          {selecionando && principal && ocorrenciasSelecionadas.length >= 2 && (
            <div className="quadro-barra-agrupar" role="region" aria-label="Agrupar ocorrências">
              <div className="quadro-barra-texto">
                <p className="quadro-barra-titulo">
                  {ocorrenciasSelecionadas.length} ocorrências ·{' '}
                  {principal.condominio_nome ?? 'Condomínio'}
                </p>
                <p className="cartao-meta quadro-barra-principal">
                  Fica como principal: {principal.descricao} ({ROTULO_STATUS[principal.status]})
                </p>
                {erroAgrupar && (
                  <p role="alert" className="campo-erro">
                    {erroAgrupar}
                  </p>
                )}
              </div>
              <button
                type="button"
                className="botao botao-principal"
                disabled={agrupando}
                onClick={agrupar}
              >
                <Layers size={16} aria-hidden />
                {agrupando ? 'Agrupando…' : 'Agrupar ocorrências'}
              </button>
            </div>
          )}
        </>
      )}

      {ocorrenciaId !== null && (
        <JanelaOcorrencia
          key={ocorrenciaId}
          ocorrencia={aberta}
          carregando={carregando}
          erro={erro}
          status={aberta && ROTULO_STATUS[aberta.status]}
          motivoIA={aberta ? motivosIA[aberta.id] : null}
          decisao={aberta && decisoes[aberta.id]}
          meuId={meuId}
          salvandoStatus={aberta?.id === salvandoId}
          erroStatus={erroStatus?.id === ocorrenciaId ? erroStatus.mensagem : undefined}
          versaoAtividade={versaoAtividade}
          aoDefinirPrioridade={(urgencia, motivo) => definirPrioridade(ocorrenciaId, urgencia, motivo)}
          aoConcluir={() => alterarStatus(ocorrenciaId, 'concluido')}
          aoTirarDoGrupo={tirarDoGrupo}
          aoDelegar={() => aberta && setDelegando({ ocorrencia: aberta, trocando: aberta.status !== 'novo' })}
          conclusao={aberta && delegacoes[aberta.id]?.concluida}
          autorConclusao={conclusao?.profiles?.nome}
          parametrosDaOcorrencia={parametrosDaOcorrencia}
          aoFechar={() => definirParametros(parametrosDaOcorrencia(null), { replace: true })}
        />
      )}

      {delegando && (
        <DelegarOcorrencia
          ocorrencia={delegando.ocorrencia}
          trocando={delegando.trocando}
          delegacaoAtiva={delegando.ocorrencia.status === 'delegado'}
          responsavelAtualId={delegacoes[delegando.ocorrencia.id]?.ativa?.funcionarioId}
          sugestao={sugestoes[delegando.ocorrencia.id]}
          jaSouResponsavel={
            delegando.ocorrencia.status === 'em_andamento' &&
            responsaveisGestor[delegando.ocorrencia.id]?.gestorId === meuId
          }
          aoDelegar={(id) => {
            setItens((atuais) =>
              atuais.map((o) => (o.id === id ? { ...o, status: 'delegado' } : o)),
            )
            setErroEnvio((atual) => (atual?.id === id ? null : atual))
            setVersaoDelegacoes((v) => v + 1)
          }}
          aoAssumir={(id) => {
            setItens((atuais) =>
              atuais.map((o) =>
                o.id === id ? { ...o, status: 'em_andamento', concluido_em: null } : o,
              ),
            )
            setErroEnvio((atual) => (atual?.id === id ? null : atual))
            setVersaoDelegacoes((v) => v + 1)
            setVersaoAtividade((v) => v + 1)
          }}
          aoFechar={() => setDelegando(null)}
        />
      )}

      {delegacaoEnviada && (
        <DelegarOcorrencia
          ocorrencia={delegacaoEnviada.ocorrencia}
          delegadoInicial={delegacaoEnviada.delegado}
          aoDelegar={() => {}}
          aoFechar={() => setDelegacaoEnviada(null)}
        />
      )}
    </section>
  )
}
