#!/usr/bin/env bash
# Управление Tildes на сервере (VPS). Запускать из клона репозитория:
#
#   bash infra/tildes.sh prod deploy        обновить код из origin/main, бэкап базы, пересобрать и перезапустить prod
#   bash infra/tildes.sh test deploy        то же для test из origin/develop (без бэкапа перед деплоем)
#   bash infra/tildes.sh <env> backup       бэкап базы сейчас
#   bash infra/tildes.sh <env> backups      список бэкапов
#   bash infra/tildes.sh <env> restore F    восстановить базу из бэкапа F (имя файла из списка или путь в /backups)
#   bash infra/tildes.sh <env> ps|logs [сервис]|manage <команда Django>|compose <аргументы docker compose>
#   bash infra/tildes.sh edge init          первый выпуск сертификатов Let's Encrypt и запуск edge-nginx
#   bash infra/tildes.sh edge up|reload|logs
#
# Файлы окружений: infra/env/prod.env, infra/env/test.env, infra/env/edge.env (шаблоны — *.env.example).
set -euo pipefail

INFRA="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$INFRA")"
ENV_NAME="${1:-}"
CMD="${2:-}"
shift 2 2>/dev/null || true

die() { echo "Ошибка: $*" >&2; exit 1; }
need_file() { [ -f "$1" ] || die "нет $1 — скопируйте шаблон ${1}.example и заполните"; }

# ---------------------------------------------------------------- edge
if [ "$ENV_NAME" = "edge" ]; then
  need_file "$INFRA/env/edge.env"
  set -a; . "$INFRA/env/edge.env"; set +a
  edge() { docker compose --env-file "$INFRA/env/edge.env" -f "$INFRA/docker-compose.edge.yml" "$@"; }
  docker network inspect tildes-edge >/dev/null 2>&1 || docker network create tildes-edge >/dev/null
  case "$CMD" in
    init)
      : "${PROD_DOMAIN:?}" "${TEST_DOMAIN:?}" "${LETSENCRYPT_EMAIL:?}"
      edge stop nginx 2>/dev/null || true
      issue() {  # имя сертификата, домены…
        local name="$1"; shift
        local args=(); for d in "$@"; do args+=(-d "$d"); done
        edge run --rm -p 80:80 --entrypoint certbot certbot certonly --standalone \
          --non-interactive --agree-tos -m "$LETSENCRYPT_EMAIL" --cert-name "$name" "${args[@]}" \
          ${LETSENCRYPT_STAGING:+--staging}
      }
      issue prod "$PROD_DOMAIN" "www.$PROD_DOMAIN"
      issue test "$TEST_DOMAIN"
      edge up -d
      echo "edge-nginx запущен: https://$PROD_DOMAIN и https://$TEST_DOMAIN" ;;
    up) edge up -d ;;
    reload) edge exec nginx nginx -s reload ;;
    logs) edge logs --tail=200 -f "$@" ;;
    *) die "edge: init | up | reload | logs" ;;
  esac
  exit 0
fi

# ---------------------------------------------------------------- prod / test
case "$ENV_NAME" in
  prod) BRANCH=main ;;
  test) BRANCH=develop ;;
  *) sed -n '2,15p' "$0"; exit 1 ;;
esac
ENV_FILE="$INFRA/env/$ENV_NAME.env"
need_file "$ENV_FILE"
grep -q "^TILDES_ENV=$ENV_NAME\$" "$ENV_FILE" || die "в $ENV_FILE должно быть TILDES_ENV=$ENV_NAME"

dc() { docker compose -p "tildes-$ENV_NAME" --env-file "$ENV_FILE" -f "$INFRA/docker-compose.prod.yml" "$@"; }

# Ждём, пока core ответит на healthcheck (миграции, collectstatic, gunicorn)
wait_core() {
  local id state
  id="$(dc ps -q core)"
  for _ in $(seq 1 60); do
    state="$(docker inspect -f '{{.State.Health.Status}}' "$id" 2>/dev/null || echo starting)"
    [ "$state" = "healthy" ] && return 0
    sleep 5
  done
  dc logs --tail=80 core
  die "core не поднялся за 5 минут — логи выше"
}

backup_now() {
  if [ -n "$(dc ps -q db 2>/dev/null)" ]; then
    dc run --rm --no-deps backup now
  else
    echo "База ещё не запущена — бэкап пропущен"
  fi
}

case "$CMD" in
  deploy)
    docker network inspect tildes-edge >/dev/null 2>&1 || docker network create tildes-edge >/dev/null
    cd "$ROOT"
    [ -z "$(git status --porcelain --untracked-files=no)" ] || die "в $ROOT есть локальные правки — на сервере код меняется только через git"
    git fetch --prune origin "$BRANCH"
    git checkout -q -B "$BRANCH" "origin/$BRANCH"
    echo "==> $ENV_NAME: $(git log -1 --format='%h %s')"
    # Скрипт мог обновиться вместе с кодом — дальше работает уже новая версия
    exec bash "$INFRA/tildes.sh" "$ENV_NAME" deploy-build ;;
  deploy-build)
    if [ "$ENV_NAME" = "prod" ]; then backup_now; fi
    dc build --pull
    dc up -d --remove-orphans
    wait_core
    docker image prune -f >/dev/null
    dc ps
    echo "==> $ENV_NAME обновлён" ;;
  backup) backup_now ;;
  backups)
    dir="$(set -a; . "$ENV_FILE"; echo "${BACKUP_DIR:-/var/backups/tildes}")/$ENV_NAME"
    ls -lh "$dir/daily" "$dir/weekly" 2>/dev/null || echo "Бэкапов пока нет ($dir)"
    echo "Последний удачный: $(cat "$dir/last-success" 2>/dev/null || echo —)" ;;
  restore)
    file="${1:?укажите файл бэкапа: bash infra/tildes.sh $ENV_NAME backups}"
    case "$file" in
      /backups/*) ;;
      daily/*|weekly/*) file="/backups/$file" ;;
      */*) die "укажите имя файла из списка backups (можно с daily/ или weekly/)" ;;
      *) file="/backups/daily/$file" ;;
    esac
    read -r -p "База $ENV_NAME будет ЗАМЕНЕНА содержимым $file. Введите имя окружения ($ENV_NAME) для подтверждения: " ok
    [ "$ok" = "$ENV_NAME" ] || die "отменено"
    backup_now
    dc stop core maintenance ai-worker 2>/dev/null || true
    dc run --rm --no-deps --entrypoint /bin/sh backup /scripts/restore.sh "$file"
    dc up -d
    wait_core
    echo "==> База $ENV_NAME восстановлена из $file (копия до восстановления — последний файл в backups)" ;;
  ps) dc ps ;;
  logs) dc logs --tail=200 -f "$@" ;;
  manage) dc exec core python manage.py "$@" ;;
  compose) dc "$@" ;;
  *) sed -n '2,15p' "$0"; exit 1 ;;
esac
