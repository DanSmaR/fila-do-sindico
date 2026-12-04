import { Building2, CircleCheck, Clock, MapPin, Repeat, Send, X } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { supabase } from '../lib/supabase'
import type { Urgencia } from '../lib/prioridade'
import { dataCompleta, tempoRelativo } from '../lib/tempo'
import { tituloDaOcorrencia } from '../lib/tituloDaOcorrencia'
import { AtividadeOcorrencia } from './AtividadeOcorrencia'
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
  status,
  motivoIA,
  decisao,
  meuId,
  salvandoStatus,
  erroStatus,
  versaoAtividade,
  aoDefinirPrioridade,
  aoConcluir,
  aoDelegar,
  conclusao,
  autorConclusao,
  aoFechar,
}: Readonly<{
  ocorrencia?: Relato
  carregando: boolean
  erro: string | null
  status?: string
  motivoIA?: string | null
  decisao?: DecisaoPrioridade
  meuId?: string
  salvandoStatus: boolean
  erroStatus?: string
  versaoAtividade: number
  aoDefinirPrioridade: (urgencia: Urgencia, motivo: string | null) => Promise<string | null>
  aoConcluir: () => void
  aoDelegar: () => void
  conclusao?: { nome: string; comentario: string | null }
  autorConclusao?: string
  aoFechar: () => void
}>) {
  const janela = useRef<HTMLDialogElement>(null)
  const conteudo = useRef<HTMLDivElement>(null)
  const fundoPressionado = useRef(false)
  const [dadosRelato, setDadosRelato] = useState<{
    origem: string
    relator: { nome: string } | null
  } | null>(null)
  const id = ocorrencia?.id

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
                <section className="detalhes-secao" aria-labelledby="titulo-relato">
                  <h3 id="titulo-relato">Relatos</h3>
                  <div className="detalhes-texto">
                    {(relator || origem) && (
                      <p className="detalhes-relator">
                        {relator && <strong>{relator}</strong>}
                        {origem && <span>{relator && ' · '}via {origem}</span>}
                      </p>
                    )}
                    <p>{ocorrencia.descricao}</p>
                  </div>
                </section>
                {ocorrencia.status === 'concluido' && (
                  <section className="detalhes-secao" aria-labelledby="titulo-conclusao">
                    <h3 id="titulo-conclusao">O que foi feito</h3>
                    <div className="detalhes-texto">
                      <p className="detalhes-autor">Conclusão por {conclusao?.nome ?? autorConclusao ?? 'pessoa não identificada'}.</p>
                      <p>{conclusao?.comentario ?? 'Sem comentário.'}</p>
                    </div>
                  </section>
                )}
                <AtividadeOcorrencia ocorrenciaId={ocorrencia.id} versao={versaoAtividade} />
              </div>
              <aside className="detalhes-resumo" aria-labelledby="titulo-resumo-ocorrencia">
                <h3 id="titulo-resumo-ocorrencia">Detalhes</h3>
                <dl>
                  <dt>Status</dt>
                  <dd>{status}</dd>
                  {prioridade && <>
                    <dt>Prioridade atual</dt>
                    <dd>{prioridade}</dd>
                  </>}
                </dl>
              </aside>
            </div>
            {ocorrencia.status !== 'concluido' && (
              <footer className="detalhes-rodape">
                <div className="detalhes-acoes">
                  {erroStatus && <p role="alert" className="aviso aviso-erro">{erroStatus}</p>}
                  {ocorrencia.status === 'delegado' && (
                    <p className="campo-ajuda" id="detalhes-aviso-concluir">
                      Ao concluir, o link da tarefa deixa de funcionar.
                    </p>
                  )}
                  {ocorrencia.status === 'novo' ? (
                    <button type="button" className="botao botao-principal" onClick={aoDelegar}>
                      <Send size={16} aria-hidden /> Delegar
                    </button>
                  ) : (
                    <>
                      <button
                        type="button"
                        className="botao botao-principal"
                        disabled={salvandoStatus}
                        aria-describedby={ocorrencia.status === 'delegado' ? 'detalhes-aviso-concluir' : undefined}
                        onClick={aoConcluir}
                      >
                        <CircleCheck size={16} aria-hidden /> {salvandoStatus ? 'Concluindo…' : 'Concluir'}
                      </button>
                      <button type="button" className="botao" disabled={salvandoStatus} onClick={aoDelegar}>
                        <Repeat size={16} aria-hidden /> Trocar responsável
                      </button>
                    </>
                  )}
                </div>
              </footer>
            )}
          </div>
        )}
      </div>
    </dialog>
  )
}
