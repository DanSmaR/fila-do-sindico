// Botões "Anterior" e "Próxima" das listas (SQUAD1-171). Com uma página só, não aparece.

type Props = {
  pagina: number
  totalPaginas: number
  aoMudar: (pagina: number) => void
  // Nome da lista para o leitor de tela, ex.: "Páginas da coluna Concluído".
  rotulo: string
}

export function Paginacao({ pagina, totalPaginas, aoMudar, rotulo }: Props) {
  if (totalPaginas <= 1) return null
  return (
    <nav className="paginacao" aria-label={rotulo}>
      <button
        type="button"
        className="botao"
        disabled={pagina <= 1}
        onClick={() => aoMudar(pagina - 1)}
      >
        Anterior
      </button>
      <span className="paginacao-posicao" aria-live="polite">
        Página {pagina} de {totalPaginas}
      </span>
      <button
        type="button"
        className="botao"
        disabled={pagina >= totalPaginas}
        onClick={() => aoMudar(pagina + 1)}
      >
        Próxima
      </button>
    </nav>
  )
}
