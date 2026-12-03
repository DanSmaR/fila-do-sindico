import { useEffect, useState, type SubmitEvent } from 'react'
import { ROTULO_URGENCIA, type Urgencia } from '../lib/prioridade'
import { supabase } from '../lib/supabase'
import './AtividadeOcorrencia.css'

type Evento = {
  evento_id: string
  ocorrido_em: string
  autor_nome: string | null
} & (
  | { tipo: 'registro' | 'conclusao'; dados: object }
  | { tipo: 'prioridade'; dados: { urgencia_definida: Urgencia; justificativa: string | null } }
  | { tipo: 'status'; dados: { status_novo: string } }
  | { tipo: 'delegacao'; dados: { funcionario_nome: string | null } }
  | { tipo: 'comentario'; dados: { texto: string } }
)

const TITULOS = {
  registro: 'Ocorrência registrada',
  prioridade: 'Prioridade definida',
  status: 'Status atualizado',
  delegacao: 'Ocorrência delegada',
  conclusao: 'Ocorrência concluída',
  comentario: 'Comentário interno',
}

const STATUS: Record<string, string> = {
  novo: 'Novo',
  em_andamento: 'Em andamento',
  delegado: 'Delegado',
  concluido: 'Concluído',
}

function detalheDoEvento(evento: Evento) {
  switch (evento.tipo) {
    case 'prioridade': {
      const prioridade = ROTULO_URGENCIA[evento.dados.urgencia_definida]
      return [prioridade, evento.dados.justificativa].filter(Boolean).join(' · ')
    }
    case 'status':
      return STATUS[evento.dados.status_novo]
    case 'delegacao':
      return evento.dados.funcionario_nome
  }
}

const LIMITE_COMENTARIO = 800
const HORA = new Intl.DateTimeFormat('pt-BR', { hour: '2-digit', minute: '2-digit' })
const DATA = new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short' })

export function AtividadeOcorrencia({ ocorrenciaId, versao }: Readonly<{
  ocorrenciaId: string
  versao: number
}>) {
  const [eventos, setEventos] = useState<Evento[]>([])
  const [carregando, setCarregando] = useState(true)
  const [erroAtividade, setErroAtividade] = useState(false)
  const [consulta, setConsulta] = useState(0)
  const [comentario, setComentario] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [erroEnvio, setErroEnvio] = useState(false)
  const texto = comentario.trim()
  const podeEnviar = texto.length > 0 && texto.length <= LIMITE_COMENTARIO && !enviando

  useEffect(() => {
    const requisicao = new AbortController()
    void supabase
      .rpc('consultar_atividade_ocorrencia', { p_ocorrencia_id: ocorrenciaId })
      .abortSignal(requisicao.signal)
      .overrideTypes<Evento[], { merge: false }>()
      .then(({ data, error }) => {
        if (requisicao.signal.aborted) return
        if (error) console.error('Erro ao consultar atividade da ocorrência', error)
        else setEventos(Array.isArray(data) ? data : [])
        setErroAtividade(Boolean(error))
        setCarregando(false)
      })
    return () => requisicao.abort()
  }, [ocorrenciaId, consulta, versao])

  function atualizarAtividade() {
    setCarregando(true)
    setErroAtividade(false)
    setConsulta((anterior) => anterior + 1)
  }

  async function adicionarComentario(evento: SubmitEvent<HTMLFormElement>) {
    evento.preventDefault()
    if (!podeEnviar) return
    setEnviando(true)
    setErroEnvio(false)
    const { error } = await supabase.rpc('adicionar_comentario_ocorrencia', {
      p_ocorrencia_id: ocorrenciaId,
      p_texto: texto,
    })
    setEnviando(false)
    if (error) {
      console.error('Erro ao adicionar comentário interno', error)
      setErroEnvio(true)
      return
    }
    setComentario('')
    atualizarAtividade()
  }

  return (
    <section className="detalhes-secao atividade-ocorrencia" aria-labelledby="titulo-atividade">
      <h3 id="titulo-atividade">Atividade e comentários</h3>
      {carregando && <p role="status" className="estado-vazio">Carregando atividade…</p>}
      {erroAtividade && (
        <div className="atividade-erro">
          <p role="alert" className="aviso aviso-erro">Não foi possível carregar a atividade.</p>
          <button type="button" className="botao" onClick={atualizarAtividade}>Tentar novamente</button>
        </div>
      )}
      {!carregando && !erroAtividade && eventos.length === 0 && (
        <p className="estado-vazio">Nenhuma atividade registrada.</p>
      )}
      {eventos.length > 0 && (
        <ol className="atividade-lista" aria-label="Histórico da ocorrência">
          {eventos.map((evento) => {
            const detalhe = detalheDoEvento(evento)
            const autor = evento.autor_nome ?? 'Autor não identificado'
            const momento = new Date(evento.ocorrido_em)
            return (
              <li key={`${evento.tipo}:${evento.evento_id}`} className="atividade-evento">
                <time className="atividade-horario" dateTime={evento.ocorrido_em}>
                  {HORA.format(momento)}
                  <span>{DATA.format(momento)}</span>
                </time>
                <span className="atividade-marcador" aria-hidden="true" />
                {evento.tipo === 'comentario' ? (
                  <div className="atividade-comentario">
                    <strong>{autor}</strong>
                    <p className="atividade-texto">{evento.dados.texto}</p>
                  </div>
                ) : (
                  <div>
                    <p>{TITULOS[evento.tipo] ?? 'Evento da ocorrência'} <span className="atividade-autor">· {autor}</span></p>
                    {detalhe && <p className="atividade-texto">{detalhe}</p>}
                  </div>
                )}
              </li>
            )
          })}
        </ol>
      )}
      <form className="atividade-formulario" onSubmit={adicionarComentario}>
        <div className="campo">
          <textarea
            rows={2}
            aria-label="Comentário interno"
            placeholder="Escreva um comentário"
            maxLength={LIMITE_COMENTARIO}
            value={comentario}
            onChange={(evento) => setComentario(evento.target.value)}
            readOnly={enviando}
            aria-describedby="ajuda-comentario"
            required
          />
        </div>
        <p className="campo-ajuda" id="ajuda-comentario">Visível apenas para gestores do condomínio.</p>
        {erroEnvio && <p role="alert" className="aviso aviso-erro">Não foi possível enviar o comentário. Tente novamente.</p>}
        <button type="submit" className="botao botao-principal" disabled={!podeEnviar}>
          {enviando ? 'Enviando…' : 'Comentar'}
        </button>
      </form>
    </section>
  )
}
