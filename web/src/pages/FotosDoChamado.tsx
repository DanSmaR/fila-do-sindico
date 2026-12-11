import { useEffect, useState } from 'react'
import { supabase } from '../lib/supabase'

// SQUAD1-162: fotos que o morador mandou pelo WhatsApp e o bot anexou ao chamado.
// O bucket é privado: cada foto abre por um link assinado que vale 1 hora. O RLS de anexos e
// do Storage só deixa o gestor do condomínio (e quem registrou) ler.

type Foto = { caminho: string; url: string }

const BUCKET = 'fotos_chamados'
const VALIDADE_DO_LINK_SEGUNDOS = 60 * 60

export function FotosDoChamado({ ocorrenciaId }: Readonly<{ ocorrenciaId: string }>) {
  const [fotos, setFotos] = useState<Foto[] | null>(null)
  const [erro, setErro] = useState(false)

  useEffect(() => {
    const consulta = new AbortController()
    async function carregar() {
      const { data, error } = await supabase
        .from('anexos')
        .select('storage_path')
        .eq('ocorrencia_id', ocorrenciaId)
        .like('tipo_mime', 'image/%')
        .order('created_at')
        .abortSignal(consulta.signal)
      if (error) throw error
      if (!data.length) return []
      const caminhos = data.map((anexo) => anexo.storage_path)
      const assinados = await supabase.storage
        .from(BUCKET)
        .createSignedUrls(caminhos, VALIDADE_DO_LINK_SEGUNDOS)
      if (assinados.error) throw assinados.error
      return assinados.data.flatMap((item) =>
        item.signedUrl && item.path ? [{ caminho: item.path, url: item.signedUrl }] : [],
      )
    }
    carregar().then(
      (lista) => {
        if (!consulta.signal.aborted) setFotos(lista)
      },
      (erroConsulta) => {
        if (consulta.signal.aborted) return
        console.error('Erro ao carregar as fotos do chamado', erroConsulta)
        setErro(true)
      },
    )
    return () => consulta.abort()
  }, [ocorrenciaId])

  if (erro) {
    return (
      <section className="detalhes-secao" aria-labelledby="titulo-fotos">
        <h3 id="titulo-fotos">Fotos</h3>
        <p role="alert" className="aviso aviso-erro">Não foi possível carregar as fotos.</p>
      </section>
    )
  }
  if (!fotos?.length) return null

  return (
    <section className="detalhes-secao" aria-labelledby="titulo-fotos">
      <h3 id="titulo-fotos">Fotos</h3>
      <ul className="detalhes-fotos">
        {fotos.map((foto, indice) => (
          <li key={foto.caminho}>
            <a href={foto.url} target="_blank" rel="noopener noreferrer">
              <img
                src={foto.url}
                alt={`Foto ${indice + 1} enviada pelo morador no WhatsApp (abre em nova aba)`}
                loading="lazy"
              />
            </a>
          </li>
        ))}
      </ul>
      <p className="campo-ajuda">Enviadas pelo morador no WhatsApp. Toque para ver em tamanho real.</p>
    </section>
  )
}
