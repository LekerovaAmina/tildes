#!/bin/sh
# Восстановление базы из бэкапа (внутри контейнера backup). Запускать через: bash infra/tildes.sh <env> restore <файл>
# Все таблицы базы заменяются содержимым архива.
set -eu
file="$1"
[ -f "$file" ] || { echo "Нет файла $file" >&2; exit 1; }
pg_restore --list "$file" > /dev/null
echo "Восстановление ${PGDATABASE} из ${file}"
pg_restore --clean --if-exists --no-owner --single-transaction --dbname="${PGDATABASE}" "$file"
echo "Готово"
