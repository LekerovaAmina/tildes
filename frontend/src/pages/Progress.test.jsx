import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { api } from '../api/client.js'
import { SpeakingProgress } from './Progress.jsx'

vi.mock('../api/client.js', () => ({ api: { speakingProgress: vi.fn() } }))

// Ответ GET /api/progress/speaking/ (backend/speaking/stats.py → speaking_report)
const report = {
  weeks: [
    { week_start: '2026-11-23', calls: 0, answers: 0, wpm: null, speech_min: 0, long_pauses_per_10: null, score: null },
    { week_start: '2026-11-30', calls: 1, answers: 3, wpm: 58, speech_min: 0.2, long_pauses_per_10: 6.7, score: 60 },
    { week_start: '2026-12-07', calls: 2, answers: 6, wpm: 92, speech_min: 0.5, long_pauses_per_10: 1.7, score: 78 },
  ],
  calls: [
    { call_id: 11, lesson_id: 1, title: 'Танысу', date: '2026-12-01T10:00:00Z', score: 60, skills: { grammar: 60, fluency: 50 } },
    { call_id: 12, lesson_id: 2, title: 'Отбасы', date: '2026-12-08T10:00:00Z', score: 78, skills: { grammar: 72, fluency: 66 } },
  ],
  skills: [
    { key: 'grammar', name: 'Грамматика', value: 72, change: 12, calls: 2 },
    { key: 'fluency', name: 'Беглость', value: 66, change: null, calls: 2 },
  ],
  weak: {
    sounds: [{ letter: 'қ', total: 6, ok: 2, rate: 0.33 }],
    fixes: [{ code: 'long_pause', title: 'Длинные паузы', count: 3 }],
    grammar: [{ wrong: 'мен барады', right: 'мен барамын', why: 'Глагол согласуется с «мен».', date: '2026-12-08' }],
    skill: { key: 'fluency', name: 'Беглость', value: 66 },
  },
  totals: { calls: 3, answers: 9, speech_min: 0.7, days: 2 },
}

function renderBlock() {
  return render(
    <MemoryRouter>
      <SpeakingProgress />
    </MemoryRouter>
  )
}

describe('SpeakingProgress: блок «Прогресс речи» на странице «Звонки»', () => {
  it('ничего не показывает, пока звонков не было', async () => {
    api.speakingProgress.mockResolvedValue({ ...report, calls: [] })
    const { container } = renderBlock()
    await vi.waitFor(() => expect(api.speakingProgress).toHaveBeenCalledWith(8))
    expect(container).toBeEmptyDOMElement()
  })

  it('плитки, график темпа с порогом и слабые места', async () => {
    api.speakingProgress.mockResolvedValue(report)
    renderBlock()
    expect(await screen.findByRole('heading', { name: 'Прогресс речи' })).toBeInTheDocument()
    expect(screen.getByText('Минут речи', { selector: '.stat-tile span' }).nextSibling).toHaveTextContent('0,7')

    const chart = screen.getByRole('img', { name: /Темп речи по неделям/ })
    expect(within(chart).getByText('медленно — ниже 60')).toBeInTheDocument()
    expect(within(chart).getByText('92')).toBeInTheDocument() // подпись только у последней недели
    expect(within(chart).queryByText('58')).not.toBeInTheDocument()

    expect(screen.getByText('+12 к прошлым звонкам')).toBeInTheDocument()
    expect(screen.getByText('мало звонков')).toBeInTheDocument()
    expect(screen.getByText('Беглость — 66 из 100')).toBeInTheDocument()
    expect(screen.getByText('мен барамын')).toBeInTheDocument()
    expect(screen.getByText('· 3 раза')).toBeInTheDocument()
  })

  it('подсказка при наведении на неделю', async () => {
    api.speakingProgress.mockResolvedValue(report)
    renderBlock()
    const week = await screen.findByLabelText(/30 нояб\. – 6 дек\. · звонков: 1: 58 слов в минуту/)
    await userEvent.hover(week)
    expect(screen.getByRole('status')).toHaveTextContent('58 слов/мин')
  })

  it('таблица по неделям и по звонкам со ссылками на разбор', async () => {
    api.speakingProgress.mockResolvedValue(report)
    renderBlock()
    await screen.findByRole('heading', { name: 'Прогресс речи' })
    const tables = screen.getAllByRole('table', { hidden: true })
    expect(within(tables[0]).getAllByRole('row', { hidden: true })).toHaveLength(4)
    const link = within(tables[1]).getByRole('link', { name: 'Отбасы', hidden: true })
    expect(link).toHaveAttribute('href', '/lessons/2/call/report?call=12')
  })

  it('смена периода перезапрашивает отчёт', async () => {
    api.speakingProgress.mockResolvedValue(report)
    renderBlock()
    await userEvent.selectOptions(await screen.findByRole('combobox'), '12')
    expect(api.speakingProgress).toHaveBeenLastCalledWith(12)
  })
})
