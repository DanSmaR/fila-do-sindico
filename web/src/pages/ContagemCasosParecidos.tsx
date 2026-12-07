import { useEffect, useRef, useState } from 'react'
import { supabase } from '../lib/supabase'

export function ContagemCasosParecidos({ ocorrenciaId }: Readonly<{ ocorrenciaId: string }>) {
  const marcador = useRef<HTMLSpanElement>(null)
  const [total, setTotal] = useState(0)

  useEffect(() => {
    const elemento = marcador.current
    if (!elemento) return
    const consulta = new AbortController()
    // Consulta sob demanda para não buscar os casos de toda a fila ao abrir o quadro.
    const observador = new IntersectionObserver(([entrada]) => {
      if (!entrada.isIntersecting) return
      observador.disconnect()
      supabase
        .rpc('buscar_casos_parecidos', { p_ocorrencia_id: ocorrenciaId }, { head: true, count: 'exact' })
        .abortSignal(consulta.signal)
        .then(({ count, error }) => {
          if (!consulta.signal.aborted && !error) setTotal(count ?? 0)
        })
    })
    observador.observe(elemento)
    return () => {
      observador.disconnect()
      consulta.abort()
    }
  }, [ocorrenciaId])

  return (
    <span ref={marcador} className="cartao-meta quadro-casos-parecidos">
      {total > 0 && (total === 1 ? '1 caso parecido' : `${total} casos parecidos`)}
    </span>
  )
}
