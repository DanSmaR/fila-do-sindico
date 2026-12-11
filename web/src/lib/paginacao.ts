// Página seguinte nas listas do front (SQUAD1-171).
//
// O Supabase devolve no máximo 1000 linhas por consulta e corta o resto sem avisar. Por isso
// as listas leem tudo em blocos (lerTudo) e mostram 10 itens por vez (paginar). Filtros e
// ordem continuam no front, sobre a lista inteira.

export const ITENS_POR_PAGINA = 10

// Igual ao max_rows do supabase/config.toml: um bloco menor que isso é o último.
export const LINHAS_POR_BLOCO = 1000

// A consulta recebe o intervalo do bloco (para o .range) e precisa ter uma ordem estável
// (ex.: .order('id')), senão uma linha pode cair em dois blocos ou em nenhum.
export async function lerTudo<T, E = unknown>(
  consulta: (inicio: number, fim: number) => PromiseLike<{ data: T[] | null; error: E | null }>,
  linhasPorBloco = LINHAS_POR_BLOCO,
): Promise<{ data: T[]; error: E | null }> {
  const todas: T[] = []
  for (let inicio = 0; ; inicio += linhasPorBloco) {
    const { data, error } = await consulta(inicio, inicio + linhasPorBloco - 1)
    if (error) return { data: [], error }
    const bloco = data ?? []
    todas.push(...bloco)
    if (bloco.length < linhasPorBloco) return { data: todas, error: null }
  }
}

export function totalDePaginas(quantidade: number, porPagina = ITENS_POR_PAGINA): number {
  return Math.max(1, Math.ceil(quantidade / porPagina))
}

// A página pedida fica entre 1 e a última: se a lista encolheu (um item saiu da coluna, por
// exemplo), a tela mostra a última página que ainda existe em vez de uma página vazia.
export function paginar<T>(lista: T[], pagina: number, porPagina = ITENS_POR_PAGINA) {
  const totalPaginas = totalDePaginas(lista.length, porPagina)
  const atual = Math.min(Math.max(1, Math.floor(pagina) || 1), totalPaginas)
  const inicio = (atual - 1) * porPagina
  return { itens: lista.slice(inicio, inicio + porPagina), pagina: atual, totalPaginas }
}

// Em que página está o item (para abrir a página de um card recém-agrupado, por exemplo).
export function paginaDoItem<T>(
  lista: T[],
  achar: (item: T) => boolean,
  porPagina = ITENS_POR_PAGINA,
): number {
  const posicao = lista.findIndex(achar)
  return posicao < 0 ? 1 : Math.floor(posicao / porPagina) + 1
}
