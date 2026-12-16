#!/usr/bin/env bash
# Commit seguro para varias sesiones de Claude trabajando en la misma copia (sin worktrees).
#
# Uso (desde la raíz del repo, en Git Bash):
#   bash tools/commit_sesion.sh -m "mensaje" [-p parche.diff ...] [ruta ...]
#
#   ruta ...      archivos que son enteros tuyos: entran tal cual están en la copia de trabajo
#                 (también nuevos o borrados).
#   -p parche     para un archivo compartido: un diff (git diff -- archivo, recortado a tus hunks)
#                 que se aplica sobre HEAD en el índice temporal.
#
# Qué garantiza:
#   - nunca usa el índice común (.git/index) para preparar: usa uno temporal leído de HEAD en ese momento;
#   - enseña qué entra y para si entra una ruta que no has nombrado;
#   - escribe el commit con padre = el HEAD leído y mueve main SOLO si sigue ahí
#     (update-ref con valor antiguo): si otra sesión ha hecho commit entretanto, falla sin tocar nada
#     y basta con volver a ejecutarlo;
#   - al acabar alinea el índice común con HEAD en tus rutas, para que no queden «preparadas al revés».
# No hace push.
set -euo pipefail

msg=""; patches=(); paths=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    -m) msg="$2"; shift 2 ;;
    -p) patches+=("$2"); shift 2 ;;
    *)  paths+=("$1"); shift ;;
  esac
done
[[ -n "$msg" ]] || { echo "Falta -m \"mensaje\""; exit 2; }
[[ ${#paths[@]} -gt 0 || ${#patches[@]} -gt 0 ]] || { echo "No has dado rutas ni parches"; exit 2; }

branch=$(git symbolic-ref --short HEAD)
base=$(git rev-parse HEAD)
idx=$(mktemp "${TMPDIR:-/tmp}/idx-sesion.XXXXXX")
trap 'rm -f "$idx"' EXIT

export GIT_INDEX_FILE="$idx"
git read-tree "$base"
for p in "${paths[@]}"; do
  git add -A -- "$p"
done
for f in "${patches[@]}"; do
  git apply --cached --whitespace=nowarn "$f"
done

changed=$(git diff --cached --name-only "$base")
[[ -n "$changed" ]] || { echo "No hay cambios que guardar."; exit 0; }

# rutas permitidas = las nombradas + las que tocan los parches
allowed=$(printf '%s\n' "${paths[@]}")
for f in "${patches[@]}"; do
  allowed+=$'\n'$(git apply --numstat "$f" | cut -f3)
done
bad=""
while IFS= read -r c; do
  ok=0
  while IFS= read -r a; do
    [[ -z "$a" ]] && continue
    a="${a%/}"
    if [[ "$c" == "$a" || "$c" == "$a"/* ]]; then ok=1; break; fi
  done <<< "$allowed"
  [[ $ok -eq 1 ]] || bad+="$c"$'\n'
done <<< "$changed"
if [[ -n "$bad" ]]; then
  echo "PARADO: entrarían rutas que no has nombrado:"; printf '%s' "$bad"; exit 1
fi

echo "Entra en el commit (sobre $base):"
git diff --cached --stat "$base"

tree=$(git write-tree)
unset GIT_INDEX_FILE
commit=$(printf '%s\n' "$msg" | git commit-tree "$tree" -p "$base")
if ! git update-ref "refs/heads/$branch" "$commit" "$base"; then
  echo "PARADO: otra sesión ha hecho commit mientras tanto. No se ha cambiado nada; vuelve a ejecutarlo."
  exit 1
fi
# índice común: tus rutas, como en HEAD (la copia de trabajo no se toca)
printf '%s\n' "$changed" | while IFS= read -r c; do git reset -q HEAD -- "$c"; done
echo "Hecho: $(git log --oneline -1)"
