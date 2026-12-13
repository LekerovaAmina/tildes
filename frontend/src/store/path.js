import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client.js'

// Путь обучения (ТЗ, модуль M3) — на API бэкенда (backend/learning/path.py):
//   GET  /api/levels/{code}/path/                     карта уровня: модули и уроки в 4 состояниях
//   GET  /api/lessons/{id}/                           урок: шаги (пройден / текущий / закрыт) и материал
//   POST /api/lessons/{id}/steps/{block_id}/complete/ шаг пройден → возврат на страницу урока с отметкой
// Статусы считает сервер: первый урок уровня открыт всегда, следующий — после прохождения текущего,
// шаги — строго по порядку. Звонок с персонажем — не шаг урока на сервере: он открывается после
// всех шагов, история звонков пока хранится только в браузере (API звонков — задача 17).

export const LEVEL = 'b2'

/** Шаг урока на сервере — lesson_block: words | cards | grammar | text | quiz */
export const STEP_META = {
  words: { title: 'Слова: знакомство', short: 'Слова', icon: 'book' },
  cards: { title: 'Карточки: тренировка', short: 'Карточки', icon: 'cards' },
  grammar: { title: 'Грамматика', short: 'Грамматика', icon: 'grammar' },
  text: { title: 'Текст', short: 'Текст', icon: 'text' },
  quiz: { title: 'Тест', short: 'Тест', icon: 'quiz' },
}
export const CALL = { id: 'call', type: 'call', title: 'Звонок с персонажем', short: 'Звонок', icon: 'phone' }

/** Статус урока на сервере → состояние узла на карте (LessonNode) */
export const NODE_STATE = { locked: 'locked', available: 'available', in_progress: 'progress', completed: 'done' }

const normWords = (words) => words.map((w) => ({ id: w.id, kz: w.kz, ru: w.ru, moduleId: w.module_id }))

const normStep = (s) => ({ ...(STEP_META[s.type] || { title: s.title, short: s.title, icon: 'book' }), id: s.id, type: s.type, state: s.status, completedAt: s.completed_at })

/** Краткие данные урока (карта, «следующий урок») */
export const normLessonShort = (l) =>
  l && {
    id: l.id,
    code: l.code,
    title: l.title_kz,
    titleRu: l.title_ru,
    status: l.status,
    state: NODE_STATE[l.status],
    statusLabel: l.status_label,
    stepsTotal: l.steps_total,
    stepsDone: l.steps_done,
    isDraft: l.is_draft,
  }

/** Урок целиком: шаги и материал в формате, который ждут страницы шагов */
export const normLesson = (d) => ({
  ...normLessonShort(d),
  level: d.level,
  module: { id: d.module.id, number: d.module.number, title: d.module.title_kz, titleRu: d.module.title_ru },
  steps: d.steps.map(normStep),
  words: normWords(d.words),
  grammar: d.grammar && Object.keys(d.grammar).length ? d.grammar : null,
  text: d.text,
  questions: d.questions.map((q) => ({ id: q.id, q: q.text, options: q.options })),
  nextLesson: normLessonShort(d.next_lesson),
})

const normPath = (d) => {
  const modules = d.modules.map((m) => {
    const lessons = m.lessons.map(normLessonShort)
    return {
      id: m.id,
      number: m.number,
      title: m.title_kz,
      titleRu: m.title_ru,
      emoji: m.emoji,
      lessons,
      done: lessons.filter((l) => l.status === 'completed').length,
      locked: lessons.every((l) => l.status === 'locked'),
    }
  })
  const all = modules.flatMap((m) => m.lessons.map((l) => ({ ...l, module: m })))
  return {
    level: d.level,
    modules,
    total: d.lessons_total,
    completed: d.lessons_completed,
    current: all.find((l) => l.id === d.current_lesson_id) || null,
    seesEverything: d.sees_everything,
  }
}

/** Загрузка с сервера: { data, error, reload } */
function useRemote(load, deps) {
  const [state, setState] = useState({ data: null, error: null })
  const reload = useCallback(() => {
    let alive = true
    setState((s) => ({ ...s, error: null }))
    load()
      .then((data) => alive && setState({ data, error: null }))
      .catch((error) => alive && setState({ data: null, error }))
    return () => {
      alive = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  useEffect(() => reload(), [reload])
  return { ...state, reload }
}

/** Карта уровня */
export function useLevelPath(level = LEVEL) {
  return useRemote(() => api.levelPath(level).then(normPath), [level])
}

/**
 * Урок по id. error.status: 403 — урок закрыт, 404 — нет такого (или черновик).
 * id = null — ничего не грузим (например, «Продолжить», когда всё пройдено).
 */
export function useLesson(id) {
  return useRemote(() => (id ? api.lesson(id).then(normLesson) : Promise.resolve(null)), [id])
}

/** Ссылка на шаг урока */
export const stepLink = (lessonId, stepId) => (stepId === 'call' ? `/lessons/${lessonId}/call` : `/lessons/${lessonId}/step/${stepId}`)

/** Текущий шаг урока (первый непройденный) */
export const currentStep = (lesson) => lesson?.steps.find((s) => s.state === 'current') || null

export const stepMeta = (s, lesson, quizBest) => {
  switch (s.type) {
    case 'words':
      return `${lesson.words.length} слов с переводом`
    case 'grammar':
      return lesson.grammar?.title || 'Правило урока'
    case 'cards':
      return `${lesson.words.length} карточек · «Я выучил» +10, «Учить ещё раз» +2`
    case 'text':
      return lesson.text?.title ? `${lesson.text.title} · абзацев: ${lesson.text.paragraphs.length}` : 'Текст для чтения'
    case 'quiz': {
      const best = quizBest[lesson.module.id]
      const n = lesson.questions.length
      return `${n} вопросов${best != null ? ` · лучший результат ${best}/${n}` : ' · +5 за правильный ответ'}`
    }
    case 'call':
      return '5 вопросов голосом · разбор речи в конце · открывается после всех шагов'
    default:
      return ''
  }
}

// ---------- Звонки ----------
// История звонков — на сервере (GET /api/calls/). В браузере храним отметку «звонок урока был»:
// по ней шаг «Звонок» на карте урока показывается пройденным (в т.ч. для демо-звонков без сервера).

const CALLS_KEY = (uid) => `tildes-calls-${uid}`

export function loadCalls(uid) {
  try {
    return JSON.parse(localStorage.getItem(CALLS_KEY(uid)) || '[]')
  } catch {
    return []
  }
}

function storeCalls(uid, list) {
  try {
    localStorage.setItem(CALLS_KEY(uid), JSON.stringify(list.slice(0, 30)))
  } catch {
    /* приватный режим */
  }
}

/** Отметить звонок урока завершённым. callId — звонок на сервере (null — демо-звонок), score — когда готов разбор */
export function saveCall(uid, lesson, answers, { callId = null, score = null } = {}) {
  const list = loadCalls(uid)
  list.unshift({
    lessonId: lesson.id,
    moduleId: lesson.module.id,
    title: `${lesson.code} · ${lesson.title}`,
    at: new Date().toISOString(),
    answers,
    callId,
    score,
  })
  storeCalls(uid, list)
  return list
}

/** Разбор звонка готов — запомнить оценку */
export function saveCallScore(uid, callId, score) {
  const list = loadCalls(uid)
  const call = list.find((c) => c.callId === callId)
  if (call && call.score !== score) {
    call.score = score
    storeCalls(uid, list)
  }
}

/** Звонок урока: done — уже был, current — урок пройден, можно звонить, locked — сначала шаги */
export function callState(lesson, calls) {
  if (calls.some((c) => c.lessonId === lesson.id)) return 'done'
  return lesson.status === 'completed' && lesson.steps.length > 0 ? 'current' : 'locked'
}
