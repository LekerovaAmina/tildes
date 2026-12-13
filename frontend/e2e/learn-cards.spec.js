// Сквозной сценарий ученика: вход → урок → карточки.
// Нужен запущенный сайт с загруженным контентом (manage.py load_content) и тестовый ученик из global-setup.js.
import { expect, test } from '@playwright/test'

test('вход → урок → карточки', async ({ page }) => {
  // --- Вход ---
  await page.goto('/auth')
  await expect(page.getByRole('heading', { name: 'Вход в Tildes' })).toBeVisible()
  await page.getByPlaceholder('you@mail.kz').fill(process.env.E2E_EMAIL)
  await page.getByPlaceholder('Ваш пароль').fill(process.env.E2E_PASSWORD)
  await page.getByRole('button', { name: 'Войти' }).click()
  await expect(page).toHaveURL(/\/home$/)

  // --- Первый урок: новичку открыт первый шаг, остальные закрыты ---
  const lessonUrl = await page.evaluate(async () => {
    const token = localStorage.getItem('tildes-auth-token')
    const res = await fetch('/api/levels/b2/path/', { headers: { Authorization: `Token ${token}` } })
    return `/lessons/${(await res.json()).current_lesson_id}`
  })
  await page.goto(lessonUrl)
  const steps = page.locator('.step-item')
  await expect(steps.first()).toContainText('1. Слова')
  await expect(page.locator('.step-item.is-locked').first()).toBeVisible()

  // --- Шаг «Слова» ---
  await steps.first().click()
  await page.getByRole('button', { name: /готово/ }).click()
  await expect(page).toHaveURL(new RegExp(`${lessonUrl}$`))
  await expect(steps.first()).toContainText('Пройдено')

  // --- Шаг «Карточки» ---
  await page.locator('.step-item', { hasText: 'Карточки' }).click()
  const card = page.getByRole('button', { name: 'Перевернуть карточку' })
  await expect(card).toBeVisible()
  const total = Number((await page.locator('.player-head').innerText()).match(/1 из (\d+)/)[1])
  expect(total).toBeGreaterThan(1)

  // первая карточка: переворачиваем, смотрим перевод, отправляем в «Учить ещё раз»
  await card.click()
  await expect(card.locator('.sep')).toBeVisible()
  const answers = page.waitForResponse((r) => r.url().includes('/api/cards/answer/') && r.ok())
  await page.getByRole('button', { name: /Учить ещё раз/ }).click()
  const first = await (await answers).json()
  expect(first.interval_days).toBe(1) // SM-2: забытое слово вернётся завтра

  // остальные — «Я выучил», включая отложенное слово в блоке повторения
  for (let i = 0; i < total; i++) {
    await page.getByRole('button', { name: /Я выучил/ }).click()
  }
  await expect(page.getByRole('heading', { name: 'Керемет!' })).toBeVisible()
  await expect(page.getByText('Эти слова вернутся в «Повторение» завтра:')).toBeVisible()
  await expect(page.locator('.result-stats')).toContainText(String(total))

  await page.getByRole('button', { name: 'Готово' }).click()
  await expect(page).toHaveURL(new RegExp(`${lessonUrl}$`))
  await expect(page.locator('.step-item', { hasText: 'Карточки' })).toContainText('Пройдено')

  // --- Слова попали в расписание SM-2: сегодня повторять нечего, следующие — завтра ---
  await page.goto('/review')
  await expect(page.getByRole('heading', { name: 'На сегодня всё повторено' })).toBeVisible()
  await expect(page.getByText(/Следующее повторение — завтра/)).toBeVisible()
})
