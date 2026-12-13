// Перед тестами регистрирует нового ученика через API сайта: email на @e2e.test, случайный пароль.
// Данные передаются тестам через переменные окружения процесса и нигде не сохраняются.
import { randomBytes } from 'node:crypto'

export default async function globalSetup(config) {
  const base = config.projects[0].use.baseURL
  const email = `pw-${Date.now()}-${randomBytes(3).toString('hex')}@e2e.test`
  const password = randomBytes(18).toString('base64url')
  const res = await fetch(`${base}/api/auth/register/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password, name: 'Тест Playwright' }),
  })
  if (!res.ok) {
    throw new Error(`Не удалось создать тестового ученика (${res.status}). Запущены ли сайт и бэкенд на ${base}?`)
  }
  process.env.E2E_EMAIL = email
  process.env.E2E_PASSWORD = password
}
