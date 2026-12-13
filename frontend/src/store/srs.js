// Логика интервального повторения карточек.
//
// 1. Основной проход: все слова темы по одному разу (в случайном порядке).
//    «Учить ещё раз» откладывает слово в блок повторения.
// 2. Блок повторения (в конце): только отложенные слова. Если слово снова
//    «Учить ещё раз», оно возвращается в очередь не сразу, а через
//    REPEAT_GAP карточек (8–12), чтобы не мелькало каждые 5–7 слов.
//    Если в очереди меньше карточек — слово уходит в конец.
// 3. Режим «Повторение»: расписание SM-2 на бэкенде (backend/learning/srs.py).
//    Каждое слово получает срок (due_at): «Выучил» — интервал растёт 1 → 6 → ×лёгкость дней,
//    «Учить ещё раз» — слово вернётся завтра. Колода — слова, срок которых пришёл.

export const REPEAT_GAP = { min: 8, max: 12 }

export function shuffle(arr) {
  const a = [...arr]
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1))
    ;[a[i], a[j]] = [a[j], a[i]]
  }
  return a
}

export function reinsert(queue, word) {
  const gap = REPEAT_GAP.min + Math.floor(Math.random() * (REPEAT_GAP.max - REPEAT_GAP.min + 1))
  const q = [...queue]
  q.splice(Math.min(gap, q.length), 0, word)
  return q
}

/** «сегодня», «завтра», «послезавтра» или «18 декабря» — когда наступит срок повторения */
export function dueLabel(iso) {
  const d = new Date(iso)
  const today = new Date()
  const days = Math.round((new Date(d.toDateString()) - new Date(today.toDateString())) / 86400000)
  if (days <= 0) return 'сегодня'
  if (days === 1) return 'завтра'
  if (days === 2) return 'послезавтра'
  return d.toLocaleDateString('ru', { day: 'numeric', month: 'long' })
}

export function wordsPlural(n) {
  const a = n % 10
  const b = n % 100
  if (a === 1 && b !== 11) return 'слово'
  if (a >= 2 && a <= 4 && !(b >= 12 && b <= 14)) return 'слова'
  return 'слов'
}

// Так же, как is_hard в backend/learning/services.py
export const isHard = (stat) => !!stat && stat.again >= 2 && stat.again >= stat.learned
