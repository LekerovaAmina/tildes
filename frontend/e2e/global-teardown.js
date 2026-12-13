// После тестов удаляет учеников @e2e.test (manage.py delete_e2e_users в контейнере core).
// Другой способ запуска бэкенда — задайте свою команду в E2E_CLEANUP или пустую строку, чтобы пропустить.
import { execSync } from 'node:child_process'

const DEFAULT = 'docker exec tildes-core-1 python manage.py delete_e2e_users'

export default async function globalTeardown() {
  const cmd = process.env.E2E_CLEANUP ?? DEFAULT
  if (!cmd) return
  try {
    console.log(execSync(cmd, { encoding: 'utf8' }).trim())
  } catch (e) {
    console.warn(`Не удалось удалить тестовых учеников: ${e.message}\nУдалите вручную: python manage.py delete_e2e_users`)
  }
}
