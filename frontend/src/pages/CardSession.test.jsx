import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client.js'
import { CardSession } from './CardSession.jsx'

vi.mock('../api/client.js', () => ({
  api: { reviewDeck: vi.fn(), reviewSummary: vi.fn() },
  errorText: (e) => String(e),
}))

const progress = {
  points: 0,
  wordStats: {},
  markWord: vi.fn(),
  completeCardTopic: vi.fn(() => Promise.resolve({ gained: 30, first: true })),
}
vi.mock('../store/progress.jsx', () => ({
  POINTS: { learned: 10, again: 2 },
  useProgress: () => progress,
}))
vi.mock('../store/content.jsx', () => ({ useContent: () => ({ getModule: () => null }) }))
vi.mock('../store/auth.jsx', () => ({ useAuth: () => ({ user: null }) }))

// Порядок карточек фиксированный, чтобы тест знал, какое слово сейчас на экране
vi.mock('../store/srs.js', async (orig) => ({ ...(await orig()), shuffle: (a) => [...a] }))

const module = {
  id: 7,
  title: 'Көңіл-күй',
  words: [
    { id: 1, kz: 'сәлем', ru: 'привет' },
    { id: 2, kz: 'үй', ru: 'дом' },
  ],
}

const card = () => screen.getByRole('button', { name: 'Перевернуть карточку' })
const answer = (name) => userEvent.click(screen.getByRole('button', { name: new RegExp(name) }))

function renderSession(props) {
  return render(
    <MemoryRouter>
      <CardSession {...props} />
    </MemoryRouter>
  )
}

describe('CardSession: карточки урока', () => {
  beforeEach(() => {
    progress.wordStats = {}
  })

  it('карточка переворачивается и показывает перевод', async () => {
    renderSession({ module })
    expect(within(card()).getByText('сәлем')).toBeInTheDocument()
    expect(within(card()).queryByText('привет')).not.toBeInTheDocument()
    await userEvent.click(card())
    expect(within(card()).getByText('привет')).toBeInTheDocument()
    expect(screen.getByText('1 из 2')).toBeInTheDocument()
  })

  it('«Учить ещё раз» возвращает слово в блок повторения, итог считает баллы', async () => {
    renderSession({ module })
    await answer('Учить ещё раз')
    expect(progress.markWord).toHaveBeenLastCalledWith(1, 'again')
    await answer('Я выучил')
    // основной проход закончен — повторяем отложенное слово
    expect(screen.getByText(/Повторяем слова, отмеченные/)).toBeInTheDocument()
    expect(within(card()).getByText('сәлем')).toBeInTheDocument()
    await answer('Я выучил')

    expect(await screen.findByText('Керемет!')).toBeInTheDocument()
    expect(progress.completeCardTopic).toHaveBeenCalledWith(7)
    expect(screen.getByText('Эти слова вернутся в «Повторение» завтра:')).toBeInTheDocument()
    // 2 + 10 + 10 за ответы и 30 за первое прохождение темы
    expect(await screen.findByText('+52')).toBeInTheDocument()
  })

  it('клавиши: пробел переворачивает, стрелки отвечают', async () => {
    renderSession({ module })
    await userEvent.keyboard(' ')
    expect(within(card()).getByText('привет')).toBeInTheDocument()
    await userEvent.keyboard('{ArrowRight}')
    expect(progress.markWord).toHaveBeenLastCalledWith(1, 'learned')
    await userEvent.keyboard('{ArrowLeft}')
    expect(progress.markWord).toHaveBeenLastCalledWith(2, 'again')
  })

  it('трудное слово помечено', () => {
    progress.wordStats = { 1: { learned: 0, again: 3 } }
    renderSession({ module })
    expect(screen.getByText('трудное')).toBeInTheDocument()
  })

  it('в шаге урока кнопка «Готово» вызывает onDone', async () => {
    const onDone = vi.fn()
    renderSession({ module: { ...module, words: [module.words[0]] }, onDone })
    await answer('Я выучил')
    await userEvent.click(await screen.findByRole('button', { name: /Готово/ }))
    expect(onDone).toHaveBeenCalled()
  })
})

describe('CardSession: «Повторение» по сроку (SM-2)', () => {
  it('берёт колоду с сервера', async () => {
    api.reviewDeck.mockResolvedValue([{ id: 5, kz: 'кітап', ru: 'книга', module_id: 1 }])
    api.reviewSummary.mockResolvedValue({ due: 1, next_due_at: null, next_count: 0, total: 1 })
    renderSession({})
    expect(await screen.findByText('кітап')).toBeInTheDocument()
    expect(screen.getByText('Повторение слов')).toBeInTheDocument()
  })

  it('когда повторять нечего — говорит, когда следующие слова', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date(2026, 11, 13, 15, 0))
    api.reviewDeck.mockResolvedValue([])
    api.reviewSummary.mockResolvedValue({
      due: 0, next_due_at: new Date(2026, 11, 14).toISOString(), next_count: 4, total: 9,
    })
    renderSession({})
    expect(await screen.findByText('На сегодня всё повторено')).toBeInTheDocument()
    expect(await screen.findByText(/Следующее повторение — завтра: 4 слова/)).toBeInTheDocument()
    vi.useRealTimers()
  })

  it('новичку без расписания предлагает пройти карточки урока', async () => {
    api.reviewDeck.mockResolvedValue([])
    api.reviewSummary.mockResolvedValue({ due: 0, next_due_at: null, next_count: 0, total: 0 })
    renderSession({})
    expect(await screen.findByText('Пока нечего повторять')).toBeInTheDocument()
  })

  it('нет связи — понятная ошибка', async () => {
    api.reviewDeck.mockRejectedValue(new Error('offline'))
    api.reviewSummary.mockRejectedValue(new Error('offline'))
    await act(async () => renderSession({}))
    expect(screen.getByText('Не удалось собрать колоду')).toBeInTheDocument()
  })
})
