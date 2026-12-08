import { useEffect, useState } from 'react'
import { supabase } from '../lib/supabase'
import { dataCompleta } from '../lib/tempo'

type Mensagem = {
  id: string
  direcao: 'entrada' | 'saida'
  conteudo: string
  created_at: string
}

const TAMANHO_PAGINA = 500

async function buscarMensagens(ocorrenciaId: string, signal: AbortSignal) {
  const mensagens: Mensagem[] = []
  for (let inicio = 0; !signal.aborted; inicio += TAMANHO_PAGINA) {
    const { data, error } = await supabase
      .from('mensagens_whatsapp')
      .select('id, direcao, conteudo, created_at, conversas_whatsapp!inner()')
      .eq('conversas_whatsapp.ocorrencia_id', ocorrenciaId)
      .order('created_at')
      .order('id')
      .range(inicio, inicio + TAMANHO_PAGINA - 1)
      .abortSignal(signal)
      .returns<Mensagem[]>()
    if (error) throw error
    mensagens.push(...data)
    if (data.length < TAMANHO_PAGINA) break
  }
  return mensagens
}

export function ConversaWhatsApp({ ocorrenciaId }: Readonly<{ ocorrenciaId: string }>) {
  const [disponivel, setDisponivel] = useState(false)
  const [aberta, setAberta] = useState(false)
  const [mensagens, setMensagens] = useState<Mensagem[] | null>(null)
  const [erro, setErro] = useState(false)

  useEffect(() => {
    const consulta = new AbortController()
    // O gestor também pode registrar um relato recebido pelo WhatsApp manualmente.
    supabase
      .from('conversas_whatsapp')
      .select('id')
      .eq('ocorrencia_id', ocorrenciaId)
      .limit(1)
      .abortSignal(consulta.signal)
      .then(({ data, error }) => {
        if (consulta.signal.aborted) return
        // Um preview pode usar um banco que ainda não recebeu a migração da #87.
        if (error && error.code !== 'PGRST205' && error.code !== '42P01') {
          console.error('Erro ao procurar a conversa do WhatsApp', error)
        }
        setDisponivel(Boolean(data?.length))
      })
    return () => consulta.abort()
  }, [ocorrenciaId])

  useEffect(() => {
    if (!aberta || mensagens !== null || erro) return
    const consulta = new AbortController()
    void buscarMensagens(ocorrenciaId, consulta.signal).then(
      (dados) => {
        if (!consulta.signal.aborted) setMensagens(dados)
      },
      (erroConsulta) => {
        if (consulta.signal.aborted) return
        console.error('Erro ao carregar a conversa do WhatsApp', erroConsulta)
        setErro(true)
      },
    )
    return () => consulta.abort()
  }, [aberta, erro, mensagens, ocorrenciaId])

  if (!disponivel) return null

  return (
    <div className="detalhes-secao">
      <button
        type="button"
        className="botao"
        aria-expanded={aberta}
        aria-controls="conversa-whatsapp"
        onClick={() => {
          if (!aberta) setErro(false)
          setAberta(!aberta)
        }}
      >
        {aberta ? 'Recolher conversa' : 'Ver conversa do WhatsApp'}
      </button>
      <section id="conversa-whatsapp" aria-label="Conversa do WhatsApp" hidden={!aberta}>
        {erro && <p role="alert" className="aviso aviso-erro">Não foi possível carregar a conversa do WhatsApp.</p>}
        {!erro && mensagens === null && <p role="status" className="campo-ajuda">Carregando conversa…</p>}
        {mensagens?.length === 0 && <p className="campo-ajuda">Nenhuma mensagem registrada.</p>}
        {!!mensagens?.length && (
          <ol className="detalhes-relatos detalhes-conversa" tabIndex={0} aria-label="Mensagens do WhatsApp">
            {mensagens.map((mensagem) => (
              <li key={mensagem.id} className="detalhes-texto">
                <p className="detalhes-relator">
                  <strong>{mensagem.direcao === 'entrada' ? 'Morador' : 'Bot'}</strong>
                  {' · '}
                  <time dateTime={mensagem.created_at}>{dataCompleta(mensagem.created_at)}</time>
                </p>
                <p>{mensagem.conteudo}</p>
              </li>
            ))}
          </ol>
        )}
      </section>
    </div>
  )
}
