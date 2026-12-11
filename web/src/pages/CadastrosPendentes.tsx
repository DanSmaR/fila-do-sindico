import { CircleCheck, CircleX, Clock } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Paginacao } from '../components/Paginacao'
import { aprovarEmLote } from '../lib/aprovacaoEmLote'
import { lerTudo, paginar } from '../lib/paginacao'
import { supabase } from '../lib/supabase'
import { LIMITE_MOTIVO } from '../lib/validacao'
import { dataCompleta, tempoRelativo } from '../lib/tempo'
import './CadastrosPendentes.css'

// Cadastros aguardando aprovação, no topo do quadro. Linhas compactas com aprovação em massa
// (SQUAD1-101): regras em docs/decisoes/2026-12-02-squad1-101-aprovacao-em-massa.md.

type SolicitacaoVinculo = {
  id: string
  bloco_solicitado: string
  unidade_solicitada: string | null
  created_at: string
  solicitante: { nome: string | null } | null
  condominio: { nome: string } | null
}

const ERROS_DE_REGRA = new Set(['22023', '42501', 'P0002'])

const ERRO_APROVAR = 'Não foi possível aprovar a solicitação. Tente de novo.'

function tratarMensagemErro(error: { code?: string; message: string }, padrao: string): string {
  if (error.code && ERROS_DE_REGRA.has(error.code) && !error.message.startsWith('permission denied')) {
    return error.message
  }
  return padrao
}

// O RLS (solicitacoes_vinculo_ler_proprio_gestor_ou_admin) já devolve apenas as solicitações
// dos condomínios em que o gestor possui vínculo ativo. Lidas em blocos (SQUAD1-171): o
// Supabase corta em 1000 linhas.
function buscarSolicitacoes() {
  return lerTudo((inicio, fim) =>
    supabase
      .from('solicitacoes_vinculo')
      .select(
        'id, bloco_solicitado, unidade_solicitada, created_at, solicitante:profiles!solicitante_id(nome), condominio:condominios(nome)',
      )
      .eq('status', 'pendente')
      .order('created_at', { ascending: true })
      .order('id')
      .range(inicio, fim)
      .returns<SolicitacaoVinculo[]>(),
  )
}

// Mesma função do banco da aprovação individual. Devolve a mensagem para o gestor, ou null.
async function aprovarNoBanco(id: string): Promise<string | null> {
  const { error } = await supabase.rpc('aprovar_solicitacao_vinculo', { p_solicitacao_id: id })
  if (!error) return null
  console.error('Erro ao aprovar solicitação de vínculo', error)
  return tratarMensagemErro(error, ERRO_APROVAR)
}

function formatarLocal(bloco: string, unidade: string | null) {
  // A unidade é texto livre do cadastro. "Unidade" só entra quando o morador digitou só o
  // número (ex.: "302", "12A"); "Apto 77" ou "Casa 21" aparecem como ele escreveu.
  const texto = unidade?.trim() ?? ''
  const u = /^\d+[a-z]?$/i.test(texto) ? `Unidade ${texto}` : texto
  const b = bloco ? `Bloco ${bloco}` : ''
  if (b && u) return `${b} · ${u}`
  return b || u || 'Unidade não informada'
}

function plural(n: number, um: string, varios: string) {
  return `${n} ${n === 1 ? um : varios}`
}

export function CadastrosPendentes() {
  const [itens, setItens] = useState<SolicitacaoVinculo[]>([])
  const [carregando, setCarregando] = useState(true)
  const [erroLista, setErroLista] = useState<string | null>(null)
  // 10 por página (SQUAD1-171), das mais antigas para as mais novas.
  const [pagina, setPagina] = useState(1)

  const [processandoId, setProcessandoId] = useState<string | null>(null)
  const [acaoTipo, setAcaoTipo] = useState<'aprovar' | 'recusar' | null>(null)
  const [recusandoId, setRecusandoId] = useState<string | null>(null)
  const [motivoRecusa, setMotivoRecusa] = useState('')
  // Erro por linha: na aprovação em massa, mais de uma linha pode falhar.
  const [errosAcao, setErrosAcao] = useState<Record<string, string>>({})
  const [feedback, setFeedback] = useState<string | null>(null)

  const [selecionados, setSelecionados] = useState<Set<string>>(new Set())
  const [confirmandoLote, setConfirmandoLote] = useState(false)
  const [aprovandoLote, setAprovandoLote] = useState(false)

  const ocupado = processandoId !== null || aprovandoLote

  // Foco do teclado: ao abrir a confirmação, vai para "Confirmar"; ao cancelar, volta para
  // "Aprovar selecionados".
  const confirmarLoteRef = useRef<HTMLButtonElement>(null)
  const aprovarLoteRef = useRef<HTMLButtonElement>(null)
  const devolverFocoRef = useRef(false)

  useEffect(() => {
    if (confirmandoLote) {
      confirmarLoteRef.current?.focus()
    } else if (devolverFocoRef.current) {
      devolverFocoRef.current = false
      aprovarLoteRef.current?.focus()
    }
  }, [confirmandoLote])

  function cancelarLote() {
    devolverFocoRef.current = true
    setConfirmandoLote(false)
  }

  function carregarSolicitacoes() {
    return buscarSolicitacoes().then(({ data, error }) => {
      if (error) {
        console.error('Erro ao carregar solicitações de vínculo', error)
        setErroLista('Não foi possível carregar os cadastros pendentes.')
      } else {
        setErroLista(null)
        setItens(data)
      }
      setCarregando(false)
    })
  }

  useEffect(() => {
    carregarSolicitacoes()
  }, [])

  function tirarDaLista(ids: string[]) {
    const saem = new Set(ids)
    setItens((atuais) => atuais.filter((s) => !saem.has(s.id)))
    setSelecionados((atuais) => new Set([...atuais].filter((id) => !saem.has(id))))
    if (recusandoId && saem.has(recusandoId)) {
      setRecusandoId(null)
      setMotivoRecusa('')
    }
  }

  function definirErro(id: string, mensagem: string | null) {
    setErrosAcao((atuais) => {
      const novos = { ...atuais }
      if (mensagem) novos[id] = mensagem
      else delete novos[id]
      return novos
    })
  }

  async function aprovarSolicitacao(solicitacao: SolicitacaoVinculo) {
    const nomeMorador = solicitacao.solicitante?.nome ?? 'Morador'
    definirErro(solicitacao.id, null)
    setFeedback(null)
    setConfirmandoLote(false)
    setProcessandoId(solicitacao.id)
    setAcaoTipo('aprovar')

    const mensagem = await aprovarNoBanco(solicitacao.id)
    if (mensagem) {
      definirErro(solicitacao.id, mensagem)
    } else {
      tirarDaLista([solicitacao.id])
      setFeedback(`Cadastro de ${nomeMorador} aprovado com sucesso.`)
    }

    setProcessandoId(null)
    setAcaoTipo(null)
  }

  async function aprovarSelecionados() {
    // Na ordem da lista, a mais antiga primeiro.
    const ids = itens.filter((s) => selecionados.has(s.id)).map((s) => s.id)
    setConfirmandoLote(false)
    setFeedback(null)
    setErrosAcao({})
    setAprovandoLote(true)

    const { aprovados, falhas } = await aprovarEmLote(ids, aprovarNoBanco)

    tirarDaLista(aprovados)
    setErrosAcao(Object.fromEntries(falhas.map((f) => [f.id, f.mensagem])))
    if (aprovados.length > 0) {
      setFeedback(
        `${plural(aprovados.length, 'cadastro aprovado', 'cadastros aprovados')} com sucesso.` +
          (falhas.length > 0
            ? ` ${plural(falhas.length, 'não pôde', 'não puderam')} ser ${falhas.length === 1 ? 'aprovado' : 'aprovados'}.`
            : ''),
      )
    }
    setAprovandoLote(false)
  }

  function alternarSelecao(id: string) {
    setConfirmandoLote(false)
    setSelecionados((atuais) => {
      const novos = new Set(atuais)
      if (novos.has(id)) novos.delete(id)
      else novos.add(id)
      return novos
    })
  }

  const atual = paginar(itens, pagina)

  // "Selecionar todos" marca só os da página aberta (decisão da Riane, SQUAD1-171): o gestor
  // não aprova sem querer um cadastro que não viu. O que já foi marcado em outra página fica.
  const todosSelecionados =
    atual.itens.length > 0 && atual.itens.every((s) => selecionados.has(s.id))

  function alternarTodos() {
    setConfirmandoLote(false)
    setSelecionados((atuais) => {
      const novos = new Set(atuais)
      for (const s of atual.itens) {
        if (todosSelecionados) novos.delete(s.id)
        else novos.add(s.id)
      }
      return novos
    })
  }

  function iniciarRecusa(solicitacaoId: string) {
    definirErro(solicitacaoId, null)
    setConfirmandoLote(false)
    setRecusandoId(solicitacaoId)
    setMotivoRecusa('')
  }

  function cancelarRecusa() {
    if (recusandoId) definirErro(recusandoId, null)
    setRecusandoId(null)
    setMotivoRecusa('')
  }

  async function confirmarRecusa(solicitacao: SolicitacaoVinculo) {
    const motivoLimpo = motivoRecusa.trim()
    if (!motivoLimpo) {
      definirErro(solicitacao.id, 'Informe o motivo da recusa.')
      return
    }

    const nomeMorador = solicitacao.solicitante?.nome ?? 'Morador'
    definirErro(solicitacao.id, null)
    setFeedback(null)
    setProcessandoId(solicitacao.id)
    setAcaoTipo('recusar')

    const { error } = await supabase.rpc('recusar_solicitacao_vinculo', {
      p_solicitacao_id: solicitacao.id,
      p_motivo: motivoLimpo,
    })

    if (error) {
      console.error('Erro ao recusar solicitação de vínculo', error)
      definirErro(
        solicitacao.id,
        tratarMensagemErro(error, 'Não foi possível recusar a solicitação. Tente de novo.'),
      )
    } else {
      tirarDaLista([solicitacao.id])
      setFeedback(`Cadastro de ${nomeMorador} recusado.`)
    }

    setProcessandoId(null)
    setAcaoTipo(null)
  }

  // Sem cadastro pendente, a seção não aparece (SQUAD1-101). O aviso de sucesso continua
  // visível depois de aprovar o último.
  if (!carregando && !erroLista && itens.length === 0) {
    return feedback ? (
      <p role="status" className="aviso aviso-sucesso cadastros-aviso">
        {feedback}
      </p>
    ) : null
  }

  const quantosSelecionados = itens.filter((s) => selecionados.has(s.id)).length

  return (
    <section className="cadastros-pendentes" aria-labelledby="titulo-cadastros">
      <div className="cadastros-cabecalho">
        <h2 id="titulo-cadastros">Cadastros aguardando aprovação</h2>
        {!carregando && !erroLista && (
          <span className="contador" aria-label={`${itens.length} cadastros pendentes`}>
            {itens.length}
          </span>
        )}
      </div>

      {feedback && (
        <p role="status" className="aviso aviso-sucesso cadastros-aviso">
          {feedback}
        </p>
      )}

      {carregando && <p className="estado-vazio">Carregando…</p>}

      {!carregando && erroLista && (
        <p role="alert" className="aviso aviso-erro">
          {erroLista}
        </p>
      )}

      {!carregando && !erroLista && (
        <div className="cartao cadastros-quadro">
          <div className="cadastros-barra">
            <label className="cadastros-selecionar-todos">
              <input
                type="checkbox"
                checked={todosSelecionados}
                disabled={ocupado}
                onChange={alternarTodos}
              />
              {atual.totalPaginas > 1 ? 'Selecionar todos desta página' : 'Selecionar todos'}
            </label>
            {confirmandoLote ? (
              <div className="cadastros-confirmacao" role="group" aria-label="Confirmar aprovação">
                <span>
                  Aprovar {plural(quantosSelecionados, 'cadastro', 'cadastros')}?
                </span>
                <button type="button" className="botao" onClick={cancelarLote}>
                  Cancelar
                </button>
                <button
                  ref={confirmarLoteRef}
                  type="button"
                  className="botao botao-principal"
                  onClick={aprovarSelecionados}
                >
                  Confirmar
                </button>
              </div>
            ) : (
              <button
                ref={aprovarLoteRef}
                type="button"
                className="botao botao-principal"
                disabled={quantosSelecionados === 0 || ocupado}
                onClick={() => setConfirmandoLote(true)}
              >
                <CircleCheck size={16} aria-hidden />
                {aprovandoLote
                  ? 'Aprovando…'
                  : quantosSelecionados > 0
                    ? `Aprovar selecionados (${quantosSelecionados})`
                    : 'Aprovar selecionados'}
              </button>
            )}
          </div>

          <ul className="cadastros-lista">
            {atual.itens.map((s) => {
              const estaProcessando = processandoId === s.id
              const emRecusa = recusandoId === s.id
              const nomeMorador = s.solicitante?.nome ?? 'Morador'
              const nomeCondominio = s.condominio?.nome ?? 'Condomínio'
              const localFormatado = formatarLocal(s.bloco_solicitado, s.unidade_solicitada)
              const erro = errosAcao[s.id]

              return (
                <li key={s.id} className="cadastro-linha">
                  <div className="cadastro-linha-principal">
                    {/* O label em volta dá à caixa a mesma área de toque dos botões. */}
                    <label className="cadastro-caixa-area">
                      <input
                        type="checkbox"
                        className="cadastro-caixa"
                        checked={selecionados.has(s.id)}
                        disabled={ocupado}
                        onChange={() => alternarSelecao(s.id)}
                        aria-label={`Selecionar ${nomeMorador}`}
                      />
                    </label>
                    <div className="cadastro-dados">
                      <p className="cadastro-nome">{nomeMorador}</p>
                      <p className="cartao-meta">
                        {nomeCondominio} · {localFormatado}
                        <span className="cadastro-data">
                          <Clock size={12} aria-hidden />
                          <time dateTime={s.created_at} title={dataCompleta(s.created_at)}>
                            {tempoRelativo(s.created_at)}
                          </time>
                        </span>
                      </p>
                    </div>
                    {!emRecusa && (
                      <div className="cadastro-acoes">
                        <button
                          type="button"
                          className="botao"
                          disabled={ocupado}
                          onClick={() => iniciarRecusa(s.id)}
                          aria-label={`Recusar ${nomeMorador}`}
                        >
                          <CircleX size={16} aria-hidden /> Recusar
                        </button>
                        <button
                          type="button"
                          className="botao"
                          disabled={ocupado}
                          onClick={() => aprovarSolicitacao(s)}
                          aria-label={`Aprovar ${nomeMorador}`}
                        >
                          <CircleCheck size={16} aria-hidden />
                          {estaProcessando && acaoTipo === 'aprovar' ? 'Aprovando…' : 'Aprovar'}
                        </button>
                      </div>
                    )}
                  </div>

                  {erro && (
                    <p role="alert" className="campo-erro">
                      {erro}
                    </p>
                  )}

                  {emRecusa && (
                    <div className="cadastro-recusa">
                      <label className="campo">
                        <span className="campo-rotulo">
                          Motivo da recusa <span className="obrigatorio">*</span>
                        </span>
                        <textarea
                          required
                          disabled={ocupado}
                          maxLength={LIMITE_MOTIVO}
                          placeholder="Explique o motivo. O morador visualizará esta mensagem."
                          value={motivoRecusa}
                          onChange={(e) => setMotivoRecusa(e.target.value)}
                        />
                      </label>
                      <div className="cadastro-recusa-acoes">
                        <button
                          type="button"
                          className="botao"
                          disabled={ocupado}
                          onClick={cancelarRecusa}
                        >
                          Cancelar
                        </button>
                        <button
                          type="button"
                          className="botao botao-principal"
                          disabled={ocupado}
                          onClick={() => confirmarRecusa(s)}
                        >
                          {estaProcessando && acaoTipo === 'recusar'
                            ? 'Recusando…'
                            : 'Confirmar recusa'}
                        </button>
                      </div>
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
          <Paginacao
            pagina={atual.pagina}
            totalPaginas={atual.totalPaginas}
            rotulo="Páginas dos cadastros pendentes"
            aoMudar={(nova) => {
              setConfirmandoLote(false)
              setPagina(nova)
            }}
          />
        </div>
      )}
    </section>
  )
}
