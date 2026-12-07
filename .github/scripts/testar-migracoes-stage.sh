#!/usr/bin/env bash
set -euo pipefail

if docker container inspect supabase_db_fila-do-sindico > /dev/null 2>&1; then
  echo "Execute o teste de migrações em um ambiente isolado, sem instância local existente."
  exit 1
fi

if [[ -z "${BASE_SHA:-}" ]]; then
  git fetch origin stage
  BASE_SHA=$(git rev-parse FETCH_HEAD)
fi

anterior=$(mktemp -d)
trap 'supabase stop --no-backup' EXIT
git archive "$BASE_SHA" supabase | tar -x -C "$anterior"

supabase db start
supabase db reset --local --no-seed
supabase db reset --local
supabase test db
supabase stop --no-backup

# Os dois checkouts usam a mesma instância local, em momentos diferentes.
supabase --workdir "$anterior" db start
supabase --workdir "$anterior" db reset --local

banco() {
  docker exec supabase_db_fila-do-sindico psql -X -v ON_ERROR_STOP=1 \
    -U postgres -d postgres -At -c "$1"
}

consulta="
  select concat_ws('|', id, nome, cnpj) from public.condominios order by id;
  select concat_ws('|', id, condominio_id, registrado_por, descricao, status)
    from public.ocorrencias order by id;"
antes=$(banco "$consulta")
test -n "$antes"

supabase migration up --local
test "$(banco "$consulta")" = "$antes"
echo "Dados de exemplo preservados na atualização."
