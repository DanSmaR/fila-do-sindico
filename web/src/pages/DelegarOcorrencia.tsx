import { MessageCircle, Send } from 'lucide-react'
import { useEffect, useRef, useState, type SubmitEvent } from 'react'
import {
  funcionarioSugeridoAtivo,
  mensagemDeErroAssumir,
  mensagemDeErroDelegacao,
  ordenarFuncionariosComSugestao,
  type SugestaoDaOcorrencia,
} from '../lib/sugestaoFuncionario'
import { supabase } from '../lib/supabase'
import { linkDaTarefa, linkDoWhatsApp, mensagemDaTarefa } from '../lib/whatsapp'
import './DelegarOcorrencia.css'

// Janela "Delegar" do card do painel (SQUAD1-76, US 3): o gestor escolhe um funcionário ativo
// do condomínio, o banco gera o link e o gestor abre o WhatsApp com a mensagem pronta.
// O WhatsApp abre por um clique do gestor: aberto sozinho, o navegador bloqueia a janela.

export type OcorrenciaParaDelegar = {
  id: string
  condominio_id: string
  condominio_nome: string | null
  local: string | null
  descricao: string
}

type Funcionario = {
  id: string
  nome: string
  celular: string
  funcao: string
}

type Props = {
  ocorrencia: OcorrenciaParaDelegar
  // Troca de responsável (SQUAD1-78): a ocorrência já está delegada. O responsável atual pode
  // faltar se a lista de delegações não carregou; a janela continua sendo a de troca.
  trocando?: boolean
  responsavelAtualId?: string
  // Sugestão mais recente gravada pela IA e estado "Eu cuido" (SQUAD1-121).
  sugestao?: SugestaoDaOcorrencia
  jaSouResponsavel?: boolean
  // Quando já foi delegada direto pelo card (SQUAD1-120), abre direto na etapa do WhatsApp.
  delegadoInicial?: { nome: string; whatsapp: string }
  aoDelegar: (ocorrenciaId: string) => void
  aoAssumir?: (ocorrenciaId: string) => void
  aoFechar: () => void
}

export function DelegarOcorrencia({
  ocorrencia,
  trocando = false,
  responsavelAtualId,
  sugestao,
  jaSouResponsavel = false,
  delegadoInicial,
  aoDelegar,
  aoAssumir,
  aoFechar,
}: Props) {
  const janela = useRef<HTMLDialogElement>(null)
  const [funcionarios, setFuncionarios] = useState<Funcionario[]>([])
  const [carregando, setCarregando] = useState(!delegadoInicial)
  const [erroLista, setErroLista] = useState<string | null>(null)
  const [escolhido, setEscolhido] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [assumindo, setAssumindo] = useState(false)
  const [erro, setErro] = useState<string | null>(null)
  const [delegado, setDelegado] = useState<{ nome: string; whatsapp: string } | null>(
    delegadoInicial ?? null,
  )

  useEffect(() => {
    janela.current?.showModal()
  }, [])

  // O RLS devolve só os funcionários ativos dos condomínios em que o gestor tem vínculo ativo.
  useEffect(() => {
    if (delegadoInicial) return
    let ativo = true
    supabase
      .from('funcionarios')
      .select('id, nome, celular, funcao')
      .eq('condominio_id', ocorrencia.condominio_id)
      .eq('ativo', true)
      .order('nome')
      .returns<Funcionario[]>()
      .then(({ data, error }) => {
        if (!ativo) return
        if (error) {
          console.error('Erro ao carregar os funcionários', error)
          setErroLista('Não foi possível carregar os funcionários.')
        } else {
          setFuncionarios(data)
          const sugeridoAtivoId = funcionarioSugeridoAtivo(data, sugestao)
          if (sugeridoAtivoId) {
            setEscolhido((atual) => atual || sugeridoAtivoId)
          }
        }
        setCarregando(false)
      })
    return () => {
      ativo = false
    }
  }, [ocorrencia.condominio_id, delegadoInicial, sugestao])

  const sugeridoId = funcionarioSugeridoAtivo(funcionarios, sugestao)
  const funcionariosOrdenados = ordenarFuncionariosComSugestao(funcionarios, sugestao)
  const mostrarMotivoSemSugestao =
    sugestao?.tipo === 'sem_sugestao' && !sugestao.funcionarioDesativado

  async function delegar(evento: SubmitEvent<HTMLFormElement>) {
    evento.preventDefault()
    if (enviando || assumindo) return
    setErro(null)
    const funcionario = funcionarios.find((f) => f.id === escolhido)
    if (!funcionario) {
      setErro('Escolha um funcionário.')
      return
    }

    setEnviando(true)
    const { data: token, error } = await supabase.rpc('delegar_ocorrencia', {
      p_ocorrencia_id: ocorrencia.id,
      p_funcionario_id: funcionario.id,
    })
    setEnviando(false)

    if (error) {
      console.error('Erro ao delegar a ocorrência', error)
      setErro(mensagemDeErroDelegacao(error))
      return
    }

    // O token só volta agora: o banco guarda apenas o hash.
    const texto = mensagemDaTarefa({
      nomeFuncionario: funcionario.nome,
      nomeCondominio: ocorrencia.condominio_nome ?? '',
      local: ocorrencia.local,
      descricao: ocorrencia.descricao,
      link: linkDaTarefa(token as string),
    })
    setDelegado({ nome: funcionario.nome, whatsapp: linkDoWhatsApp(funcionario.celular, texto) })
    aoDelegar(ocorrencia.id)
  }

  async function assumir() {
    if (assumindo || enviando || jaSouResponsavel) return
    setErro(null)
    setAssumindo(true)
    const { error } = await supabase.rpc('assumir_ocorrencia', {
      p_ocorrencia_id: ocorrencia.id,
    })
    setAssumindo(false)

    if (error) {
      console.error('Erro ao assumir a ocorrência', error)
      setErro(mensagemDeErroAssumir(error))
      return
    }

    aoAssumir?.(ocorrencia.id)
    janela.current?.close()
  }

  return (
    <dialog
      ref={janela}
      className="janela"
      aria-labelledby="delegar-titulo"
      onClose={aoFechar}
    >
      <h2 id="delegar-titulo">{delegado ? 'Ocorrência delegada' : trocando ? 'Trocar responsável' : 'Delegar ocorrência'}</h2>
      <p className="cartao-meta janela-ocorrencia">
        {ocorrencia.condominio_nome ?? 'Condomínio'}
        {ocorrencia.local && ` · ${ocorrencia.local}`}
      </p>

      {delegado ? (
        <div className="formulario">
          <p>
            Agora envie o link para <strong>{delegado.nome}</strong> pelo WhatsApp.
          </p>
          <a
            className="botao botao-principal"
            href={delegado.whatsapp}
            target="_blank"
            rel="noopener noreferrer"
          >
            <MessageCircle size={16} aria-hidden /> Abrir WhatsApp
          </a>
          <p className="campo-ajuda">
            O link só aparece agora. Se fechar sem enviar, delegue de novo para gerar outro.
          </p>
          <button type="button" className="botao" onClick={() => janela.current?.close()}>
            Fechar
          </button>
        </div>
      ) : (
        <form className="formulario" onSubmit={delegar} noValidate>
          {carregando && <p className="estado-vazio">Carregando…</p>}
          {erroLista && (
            <p role="alert" className="aviso aviso-erro">
              {erroLista}
            </p>
          )}
          {!carregando && !erroLista && mostrarMotivoSemSugestao && (
            <div className="janela-sem-sugestao">
              <p className="janela-sem-sugestao-titulo">Sem sugestão de funcionário</p>
              <p className="janela-sem-sugestao-motivo">{sugestao.motivo}</p>
            </div>
          )}
          {!carregando && !erroLista && funcionarios.length === 0 && (
            <p className="estado-vazio">Nenhum funcionário ativo cadastrado neste condomínio.</p>
          )}
          {funcionariosOrdenados.length > 0 && (
            <fieldset className="janela-funcionarios">
              <legend className="campo-rotulo">Para quem?</legend>
              {funcionariosOrdenados.map((f) => {
                const ehSugerido = f.id === sugeridoId
                return (
                  <label key={f.id} className="janela-opcao">
                    <input
                      type="radio"
                      name="funcionario"
                      value={f.id}
                      checked={escolhido === f.id}
                      onChange={() => setEscolhido(f.id)}
                    />
                    <span>
                      <span className="janela-opcao-cabecalho">
                        <span className="janela-opcao-nome">{f.nome}</span>
                        {ehSugerido && <span className="janela-sugerido-etiqueta">Sugerido</span>}
                      </span>
                      <span className="cartao-meta">
                        {f.funcao}
                        {f.id === responsavelAtualId && ' · responsável atual'}
                      </span>
                      {ehSugerido && sugestao?.tipo === 'sugerido' && (
                        <span className="janela-sugestao-motivo">{sugestao.motivo}</span>
                      )}
                    </span>
                  </label>
                )
              })}
            </fieldset>
          )}

          {trocando && funcionarios.length > 0 && (
            <p className="campo-ajuda">
              O link de quem está com a tarefa deixa de funcionar. Escolher a mesma pessoa gera um
              link novo para mandar de novo.
            </p>
          )}

          {jaSouResponsavel && (
            <p className="campo-ajuda">Você já está cuidando desta ocorrência.</p>
          )}

          {erro && (
            <p role="alert" className="aviso aviso-erro">
              {erro}
            </p>
          )}

          <div className="janela-acoes">
            <button
              type="button"
              className="botao janela-eu-cuido"
              disabled={enviando || assumindo || jaSouResponsavel}
              onClick={() => void assumir()}
            >
              {assumindo ? 'Assumindo…' : 'Eu cuido'}
            </button>
            <button
              type="button"
              className="botao"
              disabled={enviando || assumindo}
              onClick={() => janela.current?.close()}
            >
              Cancelar
            </button>
            {funcionarios.length > 0 && (
              <button
                type="submit"
                className="botao botao-principal"
                disabled={enviando || assumindo || !escolhido}
              >
                <Send size={16} aria-hidden /> {enviando ? 'Delegando…' : trocando ? 'Trocar' : 'Delegar'}
              </button>
            )}
          </div>
        </form>
      )}
    </dialog>
  )
}
