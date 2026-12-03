export function tituloDaOcorrencia(relato: { titulo_curto?: string | null; descricao: string }) {
  const titulo = relato.titulo_curto?.trim()
  if (titulo) return titulo

  const texto = relato.descricao.trim().replace(/\s+/g, ' ')
  const caracteres = Array.from(texto)
  if (caracteres.length <= 60) return texto || 'Ocorrência'
  const inicio = caracteres.slice(0, 59).join('')
  const fimDaPalavra = /\s/u.test(caracteres[59])
  const trecho = fimDaPalavra ? inicio : inicio.replace(/\s+\S*$/u, '')
  return `${trecho.trimEnd()}…`
}
