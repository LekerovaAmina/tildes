import { afterEach, describe, expect, it, vi } from 'vitest'
import { dueLabel, isHard, reinsert, REPEAT_GAP, shuffle, wordsPlural } from './srs.js'

describe('srs: логика карточек на клиенте', () => {
  afterEach(() => vi.useRealTimers())

  it('shuffle не теряет и не дублирует слова и не меняет исходный массив', () => {
    const words = [1, 2, 3, 4, 5, 6]
    const out = shuffle(words)
    expect(out).toHaveLength(6)
    expect([...out].sort()).toEqual(words)
    expect(words).toEqual([1, 2, 3, 4, 5, 6])
  })

  it('reinsert возвращает слово через 8–12 карточек, а в короткой очереди — в конец', () => {
    const queue = Array.from({ length: 20 }, (_, i) => i)
    for (let k = 0; k < 20; k++) {
      const at = reinsert(queue, 'x').indexOf('x')
      expect(at).toBeGreaterThanOrEqual(REPEAT_GAP.min)
      expect(at).toBeLessThanOrEqual(REPEAT_GAP.max)
    }
    expect(reinsert([1, 2], 'x')).toEqual([1, 2, 'x'])
  })

  it('isHard — как is_hard на бэкенде', () => {
    expect(isHard(undefined)).toBe(false)
    expect(isHard({ again: 1, learned: 0 })).toBe(false)
    expect(isHard({ again: 2, learned: 2 })).toBe(true)
    expect(isHard({ again: 2, learned: 3 })).toBe(false)
  })

  it('dueLabel называет день повторения по-человечески', () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date(2026, 11, 13, 15, 0))
    expect(dueLabel(new Date(2026, 11, 13, 0, 0).toISOString())).toBe('сегодня')
    expect(dueLabel(new Date(2026, 11, 14, 0, 0).toISOString())).toBe('завтра')
    expect(dueLabel(new Date(2026, 11, 15, 0, 0).toISOString())).toBe('послезавтра')
    expect(dueLabel(new Date(2026, 11, 19, 0, 0).toISOString())).toBe('19 декабря')
  })

  it('wordsPlural склоняет «слово»', () => {
    expect([1, 2, 5, 11, 12, 21, 22, 25, 111].map(wordsPlural)).toEqual([
      'слово', 'слова', 'слов', 'слов', 'слов', 'слово', 'слова', 'слов', 'слов',
    ])
  })
})
