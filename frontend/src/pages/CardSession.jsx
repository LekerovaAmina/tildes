import { useCallback, useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api/client.js'
import Icon from '../components/Icon.jsx'
import { Button, Spinner } from '../components/ui.jsx'
import { useContent } from '../store/content.jsx'
import { POINTS, useProgress } from '../store/progress.jsx'
import { dueLabel, isHard, reinsert, shuffle, wordsPlural } from '../store/srs.js'
import { Player } from './Lesson.jsx'

// Figma «Ученик · Карточки»: шаг «Карточки» урока (LessonStep.jsx) и режим «Повторение».
// Логика сессии прежняя: основной проход → блок повторения «Учить ещё раз» → итог.

const newSession = (deck) => ({ queue: deck, phase: 'main', againList: [], total: deck.length, learned: 0, again: 0, gained: 0 })

export function CardSession({ module = null, lesson = null, stepId = null, onDone, doneBusy = false, doneError = '' }) {
  const review = !module
  const navigate = useNavigate()
  const { getModule } = useContent()
  const { wordStats, markWord, completeCardTopic } = useProgress()

  const [session, setSession] = useState(() => (module ? newSession(shuffle(module.words)) : null))
  const [loadError, setLoadError] = useState(false)
  const [flipped, setFlipped] = useState(false)
  const [bonus, setBonus] = useState(null)
  const [summary, setSummary] = useState(null) // «Повторение»: сколько слов ждёт и когда следующие (SM-2)

  useEffect(() => {
    if (!review) return
    api
      .reviewDeck()
      .then((deck) => setSession(newSession(deck.map((w) => ({ id: w.id, kz: w.kz, ru: w.ru, moduleId: w.module_id })))))
      .catch(() => setLoadError(true))
    api.reviewSummary().then(setSummary).catch(() => {})
  }, [review])

  const current = session?.queue[0]
  const phase = session?.phase

  const answer = useCallback(
    (result) => {
      if (!current) return
      markWord(current.id, result)
      setFlipped(false)
      setSession((s) => {
        const rest = s.queue.slice(1)
        const base = { ...s, [result]: s[result] + 1, gained: s.gained + POINTS[result] }
        if (s.phase === 'main') {
          const againList = result === 'again' ? [...s.againList, current] : s.againList
          if (rest.length > 0) return { ...base, queue: rest, againList }
          if (againList.length > 0) return { ...base, queue: shuffle(againList), againList, phase: 'repeat' }
          return { ...base, queue: [], againList, phase: 'done' }
        }
        const q = result === 'again' ? reinsert(rest, current) : rest
        return { ...base, queue: q, phase: q.length ? 'repeat' : 'done' }
      })
    },
    [current, markWord]
  )

  useEffect(() => {
    if (phase !== 'done' || session.total === 0) return
    completeCardTopic(module ? module.id : null)
      .then((res) => setBonus(res.gained))
      .catch(() => setBonus(0))
    // ответы уходят на сервер по одному — сводку берём чуть позже, когда последний уже записан
    if (review) setTimeout(() => api.reviewSummary().then(setSummary).catch(() => {}), 600)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [phase])

  useEffect(() => {
    const onKey = (e) => {
      if (!phase || phase === 'done') return
      if (e.code === 'Space') {
        e.preventDefault()
        setFlipped((f) => !f)
      } else if (e.key === 'ArrowRight') answer('learned')
      else if (e.key === 'ArrowLeft') answer('again')
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [answer, phase])

  const title = review ? 'Повторение слов' : 'Карточки: тренировка'

  if (loadError || (session && session.total === 0)) {
    const scheduled = summary?.total > 0
    return (
      <Player lesson={lesson} stepId={stepId} title={title} sub=" ">
        <div className="ui-card result-card">
          <div style={{ fontSize: 48 }}>{scheduled ? '✅' : '🃏'}</div>
          <h1 className="t-h1">{loadError ? 'Не удалось собрать колоду' : scheduled ? 'На сегодня всё повторено' : 'Пока нечего повторять'}</h1>
          <p className="muted">
            {loadError
              ? 'Нет связи с сервером. Попробуйте позже.'
              : scheduled && summary.next_due_at
                ? `Следующее повторение — ${dueLabel(summary.next_due_at)}: ${summary.next_count} ${wordsPlural(summary.next_count)}. Слова возвращаются тогда, когда их пора вспомнить.`
                : 'Пройдите шаг «Карточки» в любом уроке — слова появятся здесь.'}
          </p>
          <Button size="l" to="/home">
            К карте уровня
          </Button>
        </div>
      </Player>
    )
  }
  if (!session) return <Spinner />

  if (phase === 'done') {
    return (
      <Player lesson={lesson} stepId={stepId} title={title} sub="Готово">
        <div className="ui-card result-card">
          <div style={{ fontSize: 56 }}>🎉</div>
          <h1 className="t-display">Керемет!</h1>
          <p className="muted">{review ? 'Повторение завершено' : `Карточки урока «${module.title}» пройдены`}</p>
          <div className="result-stats">
            <div className="ui-stat">
              <b>{session.total}</b>
              <span>карточек</span>
            </div>
            <div className="ui-stat">
              <b>{session.againList.length}</b>
              <span>было трудных</span>
            </div>
            <div className="ui-stat" style={{ background: 'var(--brand-50)' }}>
              <b className="c-brand">+{session.gained + (bonus ?? 0)}</b>
              <span>баллов</span>
            </div>
          </div>
          {session.againList.length > 0 && (
            <div className="col" style={{ gap: 8, alignItems: 'center' }}>
              <span className="t-small muted">Эти слова вернутся в «Повторение» завтра:</span>
              <div className="row" style={{ flexWrap: 'wrap', justifyContent: 'center', gap: 8 }}>
                {session.againList.map((w) => (
                  <span key={w.id} className="chip">
                    {w.kz}
                  </span>
                ))}
              </div>
            </div>
          )}
          {review && summary && (
            <p className="t-small muted">
              {summary.due > 0
                ? `Ещё к повторению сегодня: ${summary.due} ${wordsPlural(summary.due)}`
                : summary.next_due_at
                  ? `Следующее повторение — ${dueLabel(summary.next_due_at)}: ${summary.next_count} ${wordsPlural(summary.next_count)}`
                  : ''}
            </p>
          )}
          {doneError && <p className="error-text">{doneError}</p>}
          <div className="row" style={{ flexWrap: 'wrap', justifyContent: 'center' }}>
            {onDone ? (
              <Button size="l" iconRight="arrow" disabled={doneBusy} onClick={onDone}>
                {doneBusy ? 'Сохраняем…' : 'Готово'}
              </Button>
            ) : (
              <>
                <Button size="l" to="/home">
                  К карте
                </Button>
                {(!review || summary?.due > 0) && (
                  <Button kind="secondary" size="l" icon="repeat" onClick={() => navigate('/review', { state: { again: Date.now() } })}>
                    {review ? 'Дальше' : 'Ещё раз'}
                  </Button>
                )}
              </>
            )}
          </div>
        </div>
      </Player>
    )
  }

  const stat = wordStats[current.id]
  const wordModule = getModule(current.moduleId)
  const doneMain = phase === 'main' ? session.total - session.queue.length : session.total

  return (
    <Player
      lesson={lesson}
      stepId={stepId}
      title={title}
      sub={phase === 'main' ? `${doneMain + 1} из ${session.total}` : `Блок повторения · осталось ${session.queue.length}`}
      right={
        <span className="chip hide-mobile c-brand" style={{ background: 'var(--brand-50)', borderColor: 'var(--brand-100)' }}>
          +{session.gained}
        </span>
      }
      narrow
    >
      {phase === 'repeat' && (
        <div className="info-note" style={{ background: 'var(--amber-bg)', color: 'var(--amber)' }}>
          <Icon name="repeat" size={18} /> Повторяем слова, отмеченные «Учить ещё раз»
        </div>
      )}
      <button key={`${current.id}-${session.queue.length}`} className="flash" onClick={() => setFlipped((f) => !f)} aria-label="Перевернуть карточку">
        <div className="row" style={{ gap: 8 }}>
          {review && wordModule && (
            <span className="ui-badge ui-badge-violet">
              {wordModule.emoji} {wordModule.title}
            </span>
          )}
          {isHard(stat) && <span className="ui-badge ui-badge-amber">трудное</span>}
        </div>
        <span className="t-kz">{current.kz}</span>
        {flipped ? (
          <>
            <span className="sep" />
            <span className="t-h1 muted">{current.ru}</span>
            {stat && (
              <span className="flash-hint">
                выучено {stat.learned} · ещё раз {stat.again}
              </span>
            )}
          </>
        ) : (
          <span className="flash-hint">Нажмите, чтобы увидеть перевод</span>
        )}
      </button>
      <div className="answer-row">
        <Button kind="secondary" size="l" icon="repeat" onClick={() => answer('again')}>
          Учить ещё раз · +{POINTS.again}
        </Button>
        <Button size="l" icon="check" onClick={() => answer('learned')}>
          Я выучил · +{POINTS.learned}
        </Button>
      </div>
      <div className="kbd-row">
        <span>
          <span className="kbd">Пробел</span> перевернуть
        </span>
        <span>
          <span className="kbd">←</span> ещё раз
        </span>
        <span>
          <span className="kbd">→</span> выучил
        </span>
      </div>
    </Player>
  )
}

// /review — режим «Повторение» (key — чтобы «Ещё раз» начинал заново)
export default function ReviewRoute() {
  const location = useLocation()
  return <CardSession key={location.key} />
}
