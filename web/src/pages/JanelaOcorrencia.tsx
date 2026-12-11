import { Building2, CircleCheck, Clock, MapPin, Repeat, Send, X } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { supabase } from '../lib/supabase'
import type { Urgencia } from '../lib/prioridade'
import { dataCompleta, tempoRelativo } from '../lib/tempo'
import { tituloDaOcorrencia } from '../lib/tituloDaOcorrencia'
import { AtividadeOcorrencia } from './AtividadeOcorrencia'
import { ConversaWhatsApp } from './ConversaWhatsApp'
import { FotosDoChamado } from './FotosDoChamado'
import { EtiquetaPrioridade, MotivoPrioridade, SeletorPrioridade, type DecisaoPrioridade } from './PrioridadeNoCard'
import './DelegarOcorrencia.css'
import './JanelaOcorrencia.css'

type Relato = {
  id: string
  titulo_curto?: string | null
  descricao: string
  local: string | null
  registrado_por_nome: string | null
  condominio_nome: string | null
  created_at: string
  status: 'novo' | 'em_andamento' | 'delegado' | 'concluido'
  urgencia_atual: Urgencia | null
}

type CasoParecido = {
  ocorrencia_id: string
  titulo_curto: string | null
  descricao: string
  condominio_nome: string
  comentario_conclusao: string | null
}

type DadosRelato = {
  origem: string
  relator: { nome: string } | null
}

type RelatoAgrupado = Pick<Relato, 'id' | 'descricao'> & DadosRelato & {
  registrante: { nome: string } | null
}

const ORIGENS: Record<string, string> = {
  aplicativo: 'aplicativo',
  whatsapp: 'WhatsApp',
  telefone: 'telefone',
  presencial: 'atendimento presencial',
  vistoria: 'vistoria',
}

export function JanelaOcorrencia({
  ocorrencia,
  carregando,
  erro,
  rotulosStatus,
  motivoIA,
  decisao,
  meuId,
  salvandoStatus,
  erroStatus,
  versaoAtividade,
  aoDefinirPrioridade,
  aoMudarStatus,
  aoTirarDoGrupo,
  aoDelegar,
  conclusao,
  autorConclusao,
  parametrosDaOcorrencia,
  aoFechar,
}: Readonly<{
  ocorrencia?: Relato
  carregando: boolean
  erro: string | null
  rotulosStatus: Record<Relato['status'], string>
  motivoIA?: string | null
  decisao?: DecisaoPrioridade
  meuId?: string
  salvandoStatus: boolean
  erroStatus?: string
  versaoAtividade: number
  aoDefinirPrioridade: (urgencia: Urgencia, motivo: string | null) => Promise<string | null>
  aoMudarStatus: (status: Relato['status']) => void
  aoTirarDoGrupo: (id: string) => Promise<string | null>
  aoDelegar: () => void
  conclusao?: { nome: string; comentario: string | null }
  autorConclusao?: string
  parametrosDaOcorrencia: (id: string) => URLSearchParams
  aoFechar: () => void
}>) {
  const janela = useRef<HTMLDialogElement>(null)
  const conteudo = useRef<HTMLDivElement>(null)
  const fundoPressionado = useRef(false)
  const [dadosRelato, setDadosRelato] = useState<DadosRelato | null>(null)
  const [relatos, setRelatos] = useState<RelatoAgrupado[] | null>(null)
  const [erroRelatos, setErroRelatos] = useState<string | null>(null)
  const [tirando, setTirando] = useState<string | null>(null)
  const [erroAoTirar, setErroAoTirar] = useState<string | null>(null)
  const [avisoRelatos, setAvisoRelatos] = useState<string | null>(null)
  const id = ocorrencia?.id
  const [casosParecidos, setCasosParecidos] = useState<CasoParecido[]>([])
  const [erroCasosParecidos, setErroCasosParecidos] = useState(false)
  // Resumo escrito pela IA (SQUAD1-169). Sem resumo, as mensagens ficam abertas, como antes.
  const [resumoCarregado, setResumoCarregado] = useState<{ id: string; texto: string | null } | null>(null)
  const resumo = resumoCarregado && resumoCarregado.id === id ? resumoCarregado.texto : null

  useEffect(() => {
    if (!id) return
    const consulta = new AbortController()
    supabase
      .from('resumos_ocorrencia')
      .select('texto')
      .eq('ocorrencia_id', id)
      .abortSignal(consulta.signal)
      .maybeSingle<{ texto: string }>()
      .then(({ data, error }) => {
        if (consulta.signal.aborted) return
        if (error) {
          console.error('Erro ao carregar o resumo da ocorrência', error)
          return
        }
        setResumoCarregado({ id, texto: data?.texto ?? null })
      })
    return () => consulta.abort()
  }, [id])

  useEffect(() => {
    if (!id) return
    const consulta = new AbortController()
    supabase
      .rpc('buscar_casos_parecidos', { p_ocorrencia_id: id })
      .abortSignal(consulta.signal)
      .then(({ data, error }) => {
        if (consulta.signal.aborted) return
        if (error) {
          console.error('Erro ao buscar casos parecidos', error)
          setErroCasosParecidos(true)
          return
        }
        setCasosParecidos(data ?? [])
      })
    return () => consulta.abort()
  }, [id])

  useLayoutEffect(() => {
    const dialogo = janela.current
    const focoAnterior = document.activeElement
    dialogo?.showModal()
    conteudo.current?.focus({ preventScroll: true })
    return () => {
      dialogo?.close()
      if (focoAnterior instanceof HTMLElement && focoAnterior.isConnected) {
        focoAnterior.focus({ preventScroll: true })
      }
    }
  }, [])

  useEffect(() => {
    if (!id) return
    const consulta = new AbortController()
    supabase
      .from('ocorrencias')
      .select('origem, relator:profiles!ocorrencias_relatado_por_fkey(nome)')
      .eq('id', id)
      .abortSignal(consulta.signal)
      .maybeSingle<NonNullable<typeof dadosRelato>>()
      .then(({ data, error }) => {
        if (consulta.signal.aborted) return
        if (error) console.error('Erro ao carregar quem relatou a ocorrência', error)
        setDadosRelato(data)
      })
    return () => consulta.abort()
  }, [id])

  useEffect(() => {
    if (!id) return
    const consulta = new AbortController()
    supabase
      .from('ocorrencias_agrupadas')
      .select(`
        relato:ocorrencias!ocorrencias_agrupadas_relato_fk!inner(
          id, descricao, origem,
          relator:profiles!ocorrencias_relatado_por_fkey(nome),
          registrante:profiles!ocorrencias_registrado_por_fkey(nome)
        )
      `)
      .eq('principal_id', id)
      .order('created_at')
      .order('ocorrencia_id')
      .abortSignal(consulta.signal)
      .returns<{ relato: RelatoAgrupado }[]>()
      .then(({ data, error }) => {
        if (consulta.signal.aborted) return
        if (error) {
          console.error('Erro ao carregar os relatos do grupo', error)
          setErroRelatos('Não foi possível carregar os relatos do grupo.')
        } else {
          setRelatos(data.map(({ relato }) => relato))
        }
      })
    return () => consulta.abort()
  }, [id])

  async function tirarRelato(id: string) {
    setTirando(id)
    setErroAoTirar(null)
    setAvisoRelatos(null)
    try {
      const erro = await aoTirarDoGrupo(id)
      if (erro) {
        setErroAoTirar(erro)
        return
      }
      setRelatos((atuais) => atuais?.filter((relato) => relato.id !== id) ?? null)
      setAvisoRelatos('Relato retirado do grupo.')
    } finally {
      setTirando(null)
    }
  }

  const totalRelatos = 1 + (relatos?.length ?? 0)
  const emGrupo = totalRelatos > 1
  const relator = dadosRelato?.origem === 'aplicativo'
    ? ocorrencia?.registrado_por_nome
    : dadosRelato?.relator?.nome
  const origem = dadosRelato && ORIGENS[dadosRelato.origem]
  const prioridade = ocorrencia && (ocorrencia.urgencia_atual || ocorrencia.status !== 'concluido') && (
    <div className="detalhes-prioridade">
      <EtiquetaPrioridade urgencia={ocorrencia.urgencia_atual} />
      <MotivoPrioridade
        urgencia={ocorrencia.urgencia_atual}
        motivoIA={motivoIA ?? null}
        decisao={decisao}
        meuId={meuId}
        completo
      />
      <SeletorPrioridade
        ocorrenciaId={ocorrencia.id}
        concluida={ocorrencia.status === 'concluido'}
        urgencia={ocorrencia.urgencia_atual}
        decisao={decisao}
        descricaoId="titulo-janela-ocorrencia"
        aoDefinir={aoDefinirPrioridade}
        naJanela
      />
    </div>
  )

  return (
    <dialog
      ref={janela}
      className="janela janela-detalhes"
      aria-labelledby={ocorrencia ? 'titulo-janela-ocorrencia' : 'contexto-janela-ocorrencia'}
      onCancel={(evento) => {
        evento.preventDefault()
        aoFechar()
      }}
      onPointerDown={(evento) => {
        fundoPressionado.current = evento.target === evento.currentTarget
      }}
      onClick={(evento) => {
        if (fundoPressionado.current && evento.target === evento.currentTarget) aoFechar()
        fundoPressionado.current = false
      }}
    >
      <div className="detalhes-ocorrencia" tabIndex={-1} ref={conteudo}>
        <header className="detalhes-cabecalho">
          <p id="contexto-janela-ocorrencia">
            <Building2 size={16} aria-hidden />
            {ocorrencia?.condominio_nome ?? 'Ocorrência'}
          </p>
          <button type="button" className="botao detalhes-fechar" aria-label="Fechar ocorrência" onClick={aoFechar}>
            <X size={20} aria-hidden />
          </button>
        </header>
        {carregando && <p role="status" className="estado-vazio detalhes-aviso">Carregando ocorrência…</p>}
        {erro && <p role="alert" className="aviso aviso-erro detalhes-aviso">{erro}</p>}
        {!carregando && !erro && !ocorrencia && (
          <p className="estado-vazio detalhes-aviso">Ocorrência indisponível.</p>
        )}
        {ocorrencia && (
          <div className="detalhes-corpo">
            <div className="detalhes-colunas">
              <div className="detalhes-conteudo">
                <h2 id="titulo-janela-ocorrencia">{tituloDaOcorrencia(ocorrencia)}</h2>
                <ul className="detalhes-metadados">
                  <li><MapPin size={16} aria-hidden /> {ocorrencia.local ?? 'Local não informado'}</li>
                  <li>
                    <Clock size={16} aria-hidden />
                    <time dateTime={ocorrencia.created_at} title={dataCompleta(ocorrencia.created_at)}>
                      {tempoRelativo(ocorrencia.created_at)}
                    </time>
                  </li>
                </ul>
                {resumo && (
                  <section className="detalhes-secao resumo-ia" aria-labelledby="titulo-resumo">
                    <h3 id="titulo-resumo">Resumo</h3>
                    <p>{resumo}</p>
                  </section>
                )}
                <MensagensRecolhidas recolher={resumo !== null}>
                  <section className="detalhes-secao" aria-labelledby="titulo-relato">
                    <h3 id="titulo-relato">Relatos</h3>
                    <div className="detalhes-texto">
                      {(relator || origem || emGrupo) && (
                        <div className="detalhes-cabecalho-relato">
                          {(relator || origem) && (
                            <p className="detalhes-relator">
                              {relator && <strong>{relator}</strong>}
                              {origem && <span>{relator && ' · '}via {origem}</span>}
                            </p>
                          )}
                          {emGrupo && <span className="detalhes-etiqueta-principal">Principal</span>}
                        </div>
                      )}
                      <p>{ocorrencia.descricao}</p>
                    </div>
                    {relatos === null && !erroRelatos && (
                      <p role="status" className="campo-ajuda">Carregando relatos do grupo…</p>
                    )}
                    {erroRelatos && <p role="alert" className="aviso aviso-erro">{erroRelatos}</p>}
                    {emGrupo && (
                      <ul className="detalhes-relatos">
                        {relatos?.map((relato) => {
                          const nomeRelator = relato.origem === 'aplicativo'
                            ? relato.registrante?.nome
                            : relato.relator?.nome
                          const canal = ORIGENS[relato.origem]
                          return (
                            <li key={relato.id} className="detalhes-texto">
                              {(nomeRelator || canal) && (
                                <p className="detalhes-relator">
                                  {nomeRelator && <strong>{nomeRelator}</strong>}
                                  {canal && <span>{nomeRelator && ' · '}via {canal}</span>}
                                </p>
                              )}
                              <p>{relato.descricao}</p>
                              {ocorrencia.status !== 'concluido' && (
                                <button
                                  type="button"
                                  className="botao detalhes-tirar-relato"
                                  disabled={tirando !== null || salvandoStatus}
                                  onClick={() => void tirarRelato(relato.id)}
                                >
                                  {tirando === relato.id ? 'Tirando do grupo…' : 'Tirar do grupo'}
                                </button>
                              )}
                            </li>
                          )
                        })}
                      </ul>
                    )}
                    {erroAoTirar && <p role="alert" className="aviso aviso-erro">{erroAoTirar}</p>}
                    {avisoRelatos && <p role="status" className="campo-ajuda campo-ajuda-ok">{avisoRelatos}</p>}
                  </section>
                  {dadosRelato?.origem === 'whatsapp' && (
                    <ConversaWhatsApp key={ocorrencia.id} ocorrenciaId={ocorrencia.id} />
                  )}
                </MensagensRecolhidas>
                <FotosDoChamado key={`fotos-${ocorrencia.id}`} ocorrenciaId={ocorrencia.id} />
                {ocorrencia.status === 'concluido' && (
                  <section className="detalhes-secao" aria-labelledby="titulo-conclusao">
                    <h3 id="titulo-conclusao">O que foi feito</h3>
                    <div className="detalhes-texto">
                      <p className="detalhes-autor">Conclusão por {conclusao?.nome ?? autorConclusao ?? 'pessoa não identificada'}.</p>
                      <p>{conclusao?.comentario ?? 'Sem comentário.'}</p>
                    </div>
                  </section>
                )}
                {erroCasosParecidos && (
                  <p role="alert" className="aviso aviso-erro detalhes-secao">
                    Não foi possível carregar os casos parecidos.
                  </p>
                )}
                {casosParecidos.length > 0 && (
                  <section className="detalhes-secao" aria-labelledby="titulo-casos-parecidos">
                    <h3 id="titulo-casos-parecidos">Casos parecidos já resolvidos</h3>
                    <ul className="detalhes-casos">
                      {casosParecidos.map((caso) => (
                        <li key={caso.ocorrencia_id}>
                          <Link
                            className="detalhes-caso"
                            to={{ search: parametrosDaOcorrencia(caso.ocorrencia_id).toString() }}
                          >
                            <span className="detalhes-caso-cabecalho">
                              <strong>{tituloDaOcorrencia(caso)}</strong>
                              <span className="detalhes-caso-condominio">{caso.condominio_nome}</span>
                            </span>
                            <span className="detalhes-caso-comentario">{caso.comentario_conclusao || 'Sem comentário.'}</span>
                          </Link>
                        </li>
                      ))}
                    </ul>
                  </section>
                )}
                <AtividadeOcorrencia ocorrenciaId={ocorrencia.id} versao={versaoAtividade} />
              </div>
              <aside className="detalhes-resumo" aria-labelledby="titulo-resumo-ocorrencia">
                <h3 id="titulo-resumo-ocorrencia">Detalhes</h3>
                <dl>
                  <dt>Status</dt>
                  <dd>{rotulosStatus[ocorrencia.status]}</dd>
                  {prioridade && <>
                    <dt>Prioridade atual</dt>
                    <dd>{prioridade}</dd>
                  </>}
                </dl>
              </aside>
            </div>
            <footer className="detalhes-rodape">
              {erroStatus && <p role="alert" className="aviso aviso-erro">{erroStatus}</p>}
              <label className="campo">
                <span className="campo-rotulo">Mudar status</span>
                <select
                  value={ocorrencia.status}
                  disabled={salvandoStatus || tirando !== null || relatos === null}
                  aria-describedby={ocorrencia.status === 'delegado' ? 'detalhes-aviso-concluir' : undefined}
                  onChange={(evento) => aoMudarStatus(evento.target.value as Relato['status'])}
                >
                  {ocorrencia.status === 'delegado' && <option value="delegado" disabled>Delegado</option>}
                  <option value="novo">{rotulosStatus.novo}</option>
                  <option value="em_andamento">{rotulosStatus.em_andamento}</option>
                  <option value="concluido">{rotulosStatus.concluido}</option>
                </select>
              </label>
              {ocorrencia.status !== 'concluido' && (
                <div className="detalhes-acoes">
                  {ocorrencia.status === 'delegado' && (
                    <p className="campo-ajuda" id="detalhes-aviso-concluir">
                      Ao mudar o status, o link da tarefa deixa de funcionar.
                    </p>
                  )}
                  {ocorrencia.status === 'novo' && !emGrupo ? (
                    <button type="button" className="botao botao-principal" onClick={aoDelegar}>
                      <Send size={16} aria-hidden /> Delegar
                    </button>
                  ) : (
                    <>
                      <button
                        type="button"
                        className="botao botao-principal"
                        disabled={salvandoStatus || tirando !== null || relatos === null}
                        aria-describedby={ocorrencia.status === 'delegado' ? 'detalhes-aviso-concluir' : undefined}
                        onClick={() => aoMudarStatus('concluido')}
                      >
                        <CircleCheck size={16} aria-hidden />
                        {salvandoStatus ? 'Concluindo…' : emGrupo ? `Concluir as ${totalRelatos}` : 'Concluir'}
                      </button>
                      <button type="button" className="botao" disabled={salvandoStatus || tirando !== null} onClick={aoDelegar}>
                        {ocorrencia.status === 'novo'
                          ? <><Send size={16} aria-hidden /> Delegar</>
                          : <><Repeat size={16} aria-hidden /> Trocar responsável</>}
                      </button>
                    </>
                  )}
                </div>
              )}
            </footer>
          </div>
        )}
      </div>
    </dialog>
  )
}

// Com resumo, os relatos e a conversa ficam recolhidos em "Ver mensagens" (SQUAD1-169, regra 7).
function MensagensRecolhidas({ recolher, children }: Readonly<{ recolher: boolean; children: ReactNode }>) {
  if (!recolher) return <>{children}</>
  return (
    <details className="detalhes-secao detalhes-mensagens">
      <summary>Ver mensagens</summary>
      {children}
    </details>
  )
}
