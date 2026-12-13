#!/bin/sh
# Один бэкап: pg_dump (custom-формат, сжатый) → проверка, что архив читается → ротация.
#   /backups/daily/<prefix>-ГГГГММДД-ЧЧММСС.dump   — BACKUP_KEEP_DAYS дней
#   /backups/weekly/…                              — копия воскресного, BACKUP_KEEP_WEEKS недель
#   /backups/last-success                          — время последнего удачного бэкапа (для мониторинга)
set -eu

mkdir -p /backups/daily /backups/weekly
name="${BACKUP_PREFIX:-tildes}-$(date +%Y%m%d-%H%M%S).dump"
file="/backups/daily/${name}"

pg_dump --format=custom --compress=6 --no-owner --file="${file}.part"
pg_restore --list "${file}.part" > /dev/null   # битый архив не выдаём за бэкап
mv "${file}.part" "${file}"

if [ "$(date +%u)" = "7" ]; then
  cp "${file}" "/backups/weekly/${name}"
fi

find /backups/daily -name '*.dump' -mtime "+${BACKUP_KEEP_DAYS:-14}" -delete
find /backups/weekly -name '*.dump' -mtime "+$(( ${BACKUP_KEEP_WEEKS:-8} * 7 ))" -delete
find /backups -name '*.part' -mmin +120 -delete

date -Iseconds > /backups/last-success
echo "$(date '+%F %T') бэкап готов: ${file} ($(du -h "${file}" | cut -f1))"
