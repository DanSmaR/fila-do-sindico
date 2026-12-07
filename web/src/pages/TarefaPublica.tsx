import { ChevronRight, CircleCheck, Info, Link2Off } from 'lucide-react'
import { useEffect, useState, type ReactNode, type SubmitEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { MarcaCaixa } from '../components/MarcaCaixa'
import type { Urgencia } from '../lib/prioridade'
import { supabase } from '../lib/supabase'
import {
  buscarTarefasAbertas,
  caminhoDaLista,
  idDeDelegacaoValido,
  quantasOutras,
  textoDoAviso,
} from '../lib/tarefasAbertas'
import { EtiquetaPrioridade } from './PrioridadeNoCard'
import './TarefaPublica.css'

// Página pública da tarefa delegada (SQUAD1-77, US 3). O funcionário abre o link do WhatsApp
// sem login. Usa só as funções públicas do link (SQUAD1-75): o acesso vem do token, não do
// usuário. Chamadas sempre por POST (padrão do rpc), para o token não ir para logs de URL.
//
// Tarefas abertas do funcionário (SQUAD1-131): a mesma página abre outra tarefa escolhida na
// lista (/tarefa/:token/abertas/:delegacaoId), sempre com o token do link que deu o acesso.

const LIMITE_COMENTARIO = 800

type Tarefa = {
  nome_condominio: string | null
  titulo_curto?: string | null
  urgencia?: Urgencia | null
  local: string | null
  descricao: string | null
  situacao: 'ativa' | 'concluida' | 'revogada'
}

type Estado =
  | { tipo: 'carregando' }
  | { tipo: 'erro' }
  | { tipo: 'invalida' }
  | { tipo: 'concluida' }
  | { tipo: 'revogada' }
  | { tipo: 'ativa'; tarefa: Tarefa }
  | { tipo: 'concluiu' }

// ver_tarefa_do_link devolve uma linha para o token que existe e nenhuma para o inválido. Com o
// id da delegação, a tarefa escolhida na lista; nenhuma linha se ela não for do funcionário.
async function buscarEstado(token: string, delegacaoId?: string): Promise<Estado> {
  if (delegacaoId !== undefined && !idDeDelegacaoValido(delegacaoId)) return { tipo: 'invalida' }

  let { data, error } = await supabase.rpc('ver_tarefa_do_link', {
    p_token: token,
    p_delegacao_id: delegacaoId ?? null,
  })
  // Se o front for publicado antes da migração, a tarefa do próprio link abre pela função de
  // sempre (sem título curto e sem prioridade).
  if (error?.code === 'PGRST202' && delegacaoId === undefined) {
    ;({ data, error } = await supabase.rpc('ver_tarefa', { p_token: token }))
  }
  if (error) {
    console.error('Erro ao carregar a tarefa', error)
    return { tipo: 'erro' }
  }
  const tarefa = (data as Tarefa[])[0]
  if (!tarefa) return { tipo: 'invalida' }
  if (tarefa.situacao === 'ativa') return { tipo: 'ativa', tarefa }
  return { tipo: tarefa.situacao }
}

// Comentários de conclusão dos casos parecidos (SQUAD1-118). Só o texto: a função não devolve
// link, condomínio, morador nem relato. Se falhar, a seção não aparece e a tarefa segue normal.
function CasosParecidos({ token, delegacaoId }: { token: string; delegacaoId?: string }) {
  const [comentarios, setComentarios] = useState<string[]>([])

  useEffect(() => {
    let ativo = true
    const consulta =
      delegacaoId === undefined
        ? supabase.rpc('casos_parecidos_da_tarefa', { p_token: token })
        : supabase.rpc('casos_parecidos_da_tarefa_da_lista', {
            p_token: token,
            p_delegacao_id: delegacaoId,
          })
    consulta.then(({ data, error }) => {
      if (!ativo) return
      if (error) {
        console.error('Erro ao carregar os casos parecidos', error)
        return
      }
      setComentarios((data as { comentario: string }[]).map((linha) => linha.comentario))
    })
    return () => {
      ativo = false
    }
  }, [token, delegacaoId])

  if (comentarios.length === 0) return null

  return (
    <section className="tarefa-casos" aria-labelledby="casos-parecidos-titulo">
      <h2 id="casos-parecidos-titulo">Casos parecidos já resolvidos</h2>
      <ul>
        {comentarios.map((comentario, indice) => (
          <li key={indice}>“{comentario}”</li>
        ))}
      </ul>
    </section>
  )
}

// "Você tem mais N tarefas abertas" (regras 1 e 2). Só aparece com pelo menos uma outra tarefa
// aberta. Funcionário desativado, link revogado ou falha na consulta: não aparece, e a tarefa
// segue normal.
function AvisoOutrasTarefas({ token, delegacaoId }: { token: string; delegacaoId?: string }) {
  const [outras, setOutras] = useState(0)

  useEffect(() => {
    let ativo = true
    buscarTarefasAbertas(token, delegacaoId).then((resultado) => {
      if (ativo && resultado.tipo === 'ok') setOutras(quantasOutras(resultado.lista))
    })
    return () => {
      ativo = false
    }
  }, [token, delegacaoId])

  if (outras === 0) return null

  return (
    <Link to={caminhoDaLista(token)} className="tarefa-outras">
      <span>{textoDoAviso(outras)}</span>
      <ChevronRight size={20} aria-hidden />
    </Link>
  )
}

type AvisoProps = { icone: ReactNode; titulo: string; children: ReactNode }

function Aviso({ icone, titulo, children }: AvisoProps) {
  return (
    <div className="tarefa-aviso">
      <span className="tarefa-aviso-icone">{icone}</span>
      <h1>{titulo}</h1>
      <p className="subtitulo">{children}</p>
    </div>
  )
}

type FormularioProps = {
  token: string
  delegacaoId?: string
  tarefa: Tarefa
  aoMudarEstado: (estado: Estado) => void
}

function FormularioTarefa({ token, delegacaoId, tarefa, aoMudarEstado }: FormularioProps) {
  const [comentario, setComentario] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [erro, setErro] = useState<string | null>(null)

  async function concluir(evento: SubmitEvent<HTMLFormElement>) {
    evento.preventDefault()
    setErro(null)
    setEnviando(true)

    // p_compartilhavel: esta página mostra o aviso de que o comentário ajuda casos parecidos, e
    // só ela marca o comentário como compartilhável (SQUAD1-118).
    let { error } =
      delegacaoId === undefined
        ? await supabase.rpc('concluir_tarefa', {
            p_token: token,
            p_comentario: comentario.trim() || null,
            p_compartilhavel: true,
          })
        : await supabase.rpc('concluir_tarefa_da_lista', {
            p_token: token,
            p_delegacao_id: delegacaoId,
            p_comentario: comentario.trim() || null,
            p_compartilhavel: true,
          })
    // Se o front for publicado antes da migração, a versão de três parâmetros ainda não existe:
    // conclui pela de sempre, sem compartilhar, para a tarefa não travar.
    if (error?.code === 'PGRST202' && delegacaoId === undefined) {
      ;({ error } = await supabase.rpc('concluir_tarefa', {
        p_token: token,
        p_comentario: comentario.trim() || null,
      }))
    }

    if (!error) {
      setEnviando(false)
      aoMudarEstado({ tipo: 'concluiu' })
      return
    }

    console.error('Erro ao concluir a tarefa', error)
    // O link pode ter deixado de valer com a página aberta (o síndico trocou o responsável ou
    // concluiu). Consulta de novo para mostrar o aviso certo.
    const novo = await buscarEstado(token, delegacaoId)
    setEnviando(false)
    // Só troca de tela se a situação mudou de verdade. Se a consulta também falhou (internet
    // fraca de quem está em campo), fica no formulário para não perder o comentário digitado.
    if (novo.tipo !== 'ativa' && novo.tipo !== 'erro') {
      aoMudarEstado(novo)
      return
    }
    if (novo.tipo === 'erro') {
      setErro('Não foi possível concluir a tarefa. Confira a internet e tente de novo.')
      return
    }
    setErro(
      error.code === '22023' ? error.message : 'Não foi possível concluir a tarefa. Tente de novo.',
    )
  }

  return (
    <>
      <AvisoOutrasTarefas token={token} delegacaoId={delegacaoId} />

      <h1>{tarefa.titulo_curto || 'Tarefa'}</h1>
      <p className="subtitulo">{tarefa.nome_condominio}</p>
      {/* A prioridade, com o mesmo nome que o síndico vê (regra 7). */}
      {tarefa.urgencia !== undefined && (
        <p className="tarefa-prioridade">
          <EtiquetaPrioridade urgencia={tarefa.urgencia} />
        </p>
      )}

      <dl className="tarefa-dados">
        <dt>Local</dt>
        <dd>{tarefa.local || 'Local não informado'}</dd>
        <dt>O que aconteceu</dt>
        <dd className="tarefa-descricao">{tarefa.descricao}</dd>
      </dl>

      <CasosParecidos token={token} delegacaoId={delegacaoId} />

      <form className="formulario" onSubmit={concluir} noValidate>
        <label className="campo">
          <span className="campo-rotulo">
            Comentário <span className="opcional">(opcional)</span>
          </span>
          <textarea
            maxLength={LIMITE_COMENTARIO}
            value={comentario}
            onChange={(e) => setComentario(e.target.value)}
            placeholder="Ex.: troquei o sifão da pia"
            aria-describedby="comentario-ajuda"
          />
          <span id="comentario-ajuda" className="tarefa-contador">
            Conte o que você fez, sem nomes, telefones nem senhas. Isso ajuda quem pegar um caso
            parecido. · {comentario.length}/{LIMITE_COMENTARIO}
          </span>
        </label>

        {erro && (
          <p role="alert" className="aviso aviso-erro">
            {erro}
          </p>
        )}

        <button type="submit" className="botao botao-principal" disabled={enviando}>
          <CircleCheck size={16} aria-hidden /> {enviando ? 'Concluindo…' : 'Concluir tarefa'}
        </button>
      </form>
    </>
  )
}

export function TarefaPublica() {
  const { token = '', delegacaoId } = useParams()
  const [estado, setEstado] = useState<Estado>({ tipo: 'carregando' })

  // Sobe a cada "Tentar de novo", para a busca passar pelo mesmo efeito (e pela mesma proteção
  // contra resposta que chega depois de sair da página).
  const [tentativa, setTentativa] = useState(0)

  useEffect(() => {
    let ativo = true
    buscarEstado(token, delegacaoId).then((novo) => {
      if (ativo) setEstado(novo)
    })
    return () => {
      ativo = false
    }
  }, [token, delegacaoId, tentativa])

  function tentarDeNovo() {
    setEstado({ tipo: 'carregando' })
    setTentativa((t) => t + 1)
  }

  let conteudo: ReactNode
  switch (estado.tipo) {
    case 'carregando':
      conteudo = <p className="estado-vazio">Carregando…</p>
      break
    case 'erro':
      conteudo = (
        <div className="formulario">
          <p role="alert" className="aviso aviso-erro">
            Não foi possível carregar a tarefa. Confira a internet e tente de novo.
          </p>
          <button type="button" className="botao" onClick={tentarDeNovo}>
            Tentar de novo
          </button>
        </div>
      )
      break
    case 'ativa':
      conteudo = (
        <FormularioTarefa
          key={delegacaoId ?? 'link'}
          token={token}
          delegacaoId={delegacaoId}
          tarefa={estado.tarefa}
          aoMudarEstado={setEstado}
        />
      )
      break
    case 'concluiu':
      conteudo = (
        <>
          <Aviso icone={<CircleCheck size={24} aria-hidden />} titulo="Tarefa concluída">
            Obrigado! O síndico já vê a tarefa como concluída.
          </Aviso>
          <AvisoOutrasTarefas token={token} delegacaoId={delegacaoId} />
        </>
      )
      break
    case 'concluida':
      conteudo = (
        <>
          <Aviso icone={<CircleCheck size={24} aria-hidden />} titulo="Tarefa encerrada">
            Esta tarefa já foi encerrada. Não é preciso fazer mais nada.
          </Aviso>
          <AvisoOutrasTarefas token={token} delegacaoId={delegacaoId} />
        </>
      )
      break
    case 'revogada':
      conteudo = (
        <Aviso icone={<Info size={24} aria-hidden />} titulo="Tarefa não atribuída">
          Esta tarefa não está mais atribuída a você. Se tiver dúvida, fale com o síndico.
        </Aviso>
      )
      break
    case 'invalida':
      conteudo = (
        <Aviso icone={<Link2Off size={24} aria-hidden />} titulo="Link inválido">
          Este link não existe ou está incompleto. Confira a mensagem que você recebeu.
        </Aviso>
      )
      break
  }

  return (
    <main className="tela-centralizada">
      <div className="caixa" aria-live="polite">
        <MarcaCaixa />
        {conteudo}
      </div>
    </main>
  )
}
