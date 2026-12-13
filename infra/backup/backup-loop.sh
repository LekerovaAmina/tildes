#!/bin/sh
# Сервис backup (docker-compose.prod.yml): бэкап базы каждый день в BACKUP_TIME (часовой пояс TZ).
#   sh /scripts/backup-loop.sh       — ждать и делать бэкап по расписанию
#   sh /scripts/backup-loop.sh now   — один бэкап сейчас (перед деплоем prod, вручную)
set -eu

if [ "${1:-}" = "now" ]; then
  exec /bin/sh /scripts/backup.sh
fi

echo "Бэкап базы ${PGDATABASE} каждый день в ${BACKUP_TIME} (${TZ}); хранится ${BACKUP_KEEP_DAYS} дн., воскресные — ${BACKUP_KEEP_WEEKS} нед."
while true; do
  now=$(date +%s)
  next=$(date -d "$(date +%Y-%m-%d) ${BACKUP_TIME}" +%s)
  [ "$next" -le "$now" ] && next=$((next + 86400))
  sleep $((next - now))
  /bin/sh /scripts/backup.sh || echo "$(date '+%F %T') ОШИБКА бэкапа — см. выше" >&2
done
