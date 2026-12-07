import { ChevronRight, Info } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { MarcaCaixa } from '../components/MarcaCaixa'
import {
  buscarTarefasAbertas,
  caminhoDaTarefa,
  type ResultadoTarefasAbertas,
} from '../lib/tarefasAbertas'
import { tempoRelativo } from '../lib/tempo'
import { EtiquetaPrioridade } from './PrioridadeNoCard'
import './TarefaPublica.css'

// "Suas tarefas abertas" (SQUAD1-131). Abre pelo link de qualquer tarefa do funcionário, sem
// login nem link novo. A lista já vem na ordem da regra 5 e só com o que a página da tarefa
// mostra (regra 11): título, prioridade, local e há quanto tempo foi delegada.

type Estado = { tipo: 'carregando' } | ResultadoTarefasAbertas

export function TarefasAbertas() {
  const { token = '' } = useParams()
  const [estado, setEstado] = useState<Estado>({ tipo: 'carregando' })
  const [tentativa, setTentativa] = useState(0)

  useEffect(() => {
    let ativo = true
    buscarTarefasAbertas(token).then((resultado) => {
      if (ativo) setEstado(resultado)
    })
    return () => {
      ativo = false
    }
  }, [token, tentativa])

  function tentarDeNovo() {
    setEstado({ tipo: 'carregando' })
    setTentativa((t) => t + 1)
  }

  let conteudo
  switch (estado.tipo) {
    case 'carregando':
      conteudo = <p className="estado-vazio">Carregando…</p>
      break
    case 'erro':
      conteudo = (
        <div className="formulario">
          <p role="alert" className="aviso aviso-erro">
            Não foi possível carregar as tarefas. Confira a internet e tente de novo.
          </p>
          <button type="button" className="botao" onClick={tentarDeNovo}>
            Tentar de novo
          </button>
        </div>
      )
      break
    case 'encerrado':
      conteudo = (
        <div className="tarefa-aviso">
          <span className="tarefa-aviso-icone">
            <Info size={24} aria-hidden />
          </span>
          <h1>Acesso encerrado</h1>
          <p className="subtitulo">{estado.mensagem}</p>
        </div>
      )
      break
    case 'ok':
      conteudo = (
        <>
          {estado.lista.length > 0 && (
            <p className="subtitulo tarefa-condominio">{estado.lista[0].nome_condominio}</p>
          )}
          <h1>Suas tarefas abertas</h1>
          {estado.lista.length === 0 ? (
            <p className="estado-vazio">Você não tem tarefas abertas.</p>
          ) : (
            <ul className="tarefas-abertas">
              {estado.lista.map((tarefa) => (
                <li key={tarefa.delegacao_id}>
                  <Link to={caminhoDaTarefa(token, tarefa, tarefa.eh_esta)}>
                    <span className="tarefas-abertas-texto">
                      <span className="tarefas-abertas-titulo">{tarefa.titulo}</span>
                      <EtiquetaPrioridade urgencia={tarefa.urgencia} />
                      <span className="tarefas-abertas-meta">
                        {tarefa.local || 'Local não informado'} ·{' '}
                        {tempoRelativo(tarefa.delegada_em)}
                      </span>
                    </span>
                    <ChevronRight size={20} aria-hidden />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </>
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
