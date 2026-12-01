// Путь обучения: шаги урока и состояния уроков на карте (ТЗ, модуль M3).
//
// Пока на бэкенде нет таблицы user_step_progress (задача 10 в плане), статус шагов берём
// из того, что сервер уже хранит:
//   «Слова», «Грамматика», «Текст» — readTopics (POST /api/topics/read/)
//   «Карточки» — completedCardTopics (POST /api/cards/complete/)
//   «Тест» — quizBest (POST /api/modules/<id>/quiz/)
//   «Звонок» — пока только в браузере (localStorage), API звонков — задача 17.
//
// В контенте B2 слова, грамматика, текст и тест модуля лежат в его первом уроке,
// поэтому «играбельный» урок — первый в модуле, остальные уроки показываем как «скоро».

export const STEPS = [
  { id: 'words', title: 'Слова: знакомство', short: 'Слова', icon: 'book' },
  { id: 'grammar', title: 'Грамматика', short: 'Грамматика', icon: 'grammar' },
  { id: 'cards', title: 'Карточки: тренировка', short: 'Карточки', icon: 'cards' },
  { id: 'text', title: 'Текст', short: 'Текст', icon: 'text' },
  { id: 'quiz', title: 'Тест', short: 'Тест', icon: 'quiz' },
  { id: 'call', title: 'Звонок с персонажем', short: 'Звонок', icon: 'phone' },
]

const CALLS_KEY = (uid) => `tildes-calls-${uid}`

export function loadCalls(uid) {
  try {
    return JSON.parse(localStorage.getItem(CALLS_KEY(uid)) || '[]')
  } catch {
    return []
  }
}

/** Отметить звонок урока завершённым (история — для страницы «Звонки») */
export function saveCall(uid, moduleId, answers) {
  const list = loadCalls(uid)
  list.unshift({ moduleId, at: new Date().toISOString(), answers, score: 78 })
  try {
    localStorage.setItem(CALLS_KEY(uid), JSON.stringify(list.slice(0, 30)))
  } catch {
    /* приватный режим */
  }
  return list
}

/** Какие шаги урока пройдены: { words: true, ... } */
export function stepDone(m, progress, calls) {
  const read = progress.readTopics[m.id] || {}
  return {
    words: !!read.words,
    grammar: !!read.grammar,
    cards: progress.completedCardTopics.includes(m.id),
    text: !!read.text,
    quiz: progress.quizBest[m.id] != null,
    call: calls.some((c) => c.moduleId === m.id),
  }
}

/** Шаги с состояниями done | current | locked. Шаги идут строго по порядку. */
export function lessonSteps(m, progress, calls) {
  const done = stepDone(m, progress, calls)
  let currentFound = false
  return STEPS.map((s) => {
    if (done[s.id]) return { ...s, state: 'done' }
    if (!currentFound) {
      currentFound = true
      return { ...s, state: 'current' }
    }
    return { ...s, state: 'locked' }
  })
}

export const stepMeta = (s, m, progress) => {
  switch (s.id) {
    case 'words':
      return `${m.words.length} слов с переводом`
    case 'grammar':
      return m.grammar?.title || 'Правило урока'
    case 'cards':
      return `${m.words.length} карточек · «Я выучил» +10, «Учить ещё раз» +2`
    case 'text':
      return m.text?.title ? `${m.text.title} · ${m.text.paragraphs.length} абзаца` : 'Текст для чтения'
    case 'quiz': {
      const best = progress.quizBest[m.id]
      return `${m.questions.length} вопросов${best != null ? ` · лучший результат ${best}/${m.questions.length}` : ' · +5 за правильный ответ'}`
    }
    case 'call':
      return '5 вопросов голосом · разбор речи в конце · +20'
    default:
      return ''
  }
}

/**
 * Карта уровня: для каждого модуля — уроки с состояниями.
 * locked | available | progress | done | soon
 */
export function levelPath(modules, progress, calls) {
  let prevDone = true
  return modules.map((m, mi) => {
    const steps = lessonSteps(m, progress, calls)
    const doneCount = steps.filter((s) => s.state === 'done').length
    let state
    if (doneCount === STEPS.length) state = 'done'
    else if (doneCount > 0) state = 'progress'
    else state = prevDone ? 'available' : 'locked'
    prevDone = state === 'done'
    const lessons = (m.lessons.length ? m.lessons : [m.title]).map((title, li) => ({
      key: `${m.id}-${li}`,
      code: `${m.number}.${li + 1}`,
      title,
      playable: li === 0,
      state: li === 0 ? state : 'soon',
      progress: li === 0 ? doneCount / STEPS.length : 0,
      current: li === 0 ? steps.find((s) => s.state === 'current') : null,
      stepIndex: doneCount,
    }))
    return { m, index: mi, steps, doneCount, state, lessons, locked: state === 'locked' }
  })
}

/** Урок, который ученик проходит сейчас (для карточки «Продолжить») */
export function currentLesson(path) {
  return path.find((p) => p.state === 'progress') || path.find((p) => p.state === 'available') || null
}

/** Ссылка на шаг урока */
export const stepLink = (moduleId, stepId) => (stepId === 'call' ? `/lessons/${moduleId}/call` : `/lessons/${moduleId}/step/${stepId}`)
