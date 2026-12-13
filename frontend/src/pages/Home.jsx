import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, errorText } from '../api/client.js'
import Icon from '../components/Icon.jsx'
import { TopBar } from '../components/StudentLayout.jsx'
import { Avatar, Button, LessonNode, Progress, Spinner } from '../components/ui.jsx'
import { useAuth } from '../store/auth.jsx'
import { currentStep, stepLink, useLesson, useLevelPath } from '../store/path.js'
import { streakOf, useProgress } from '../store/progress.jsx'
import { dueLabel, wordsPlural } from '../store/srs.js'

// Figma «Ученик · Главная (карта уровня)»: модули и уроки змейкой, справа — «Продолжить», серия, рейтинг.
// Карта — GET /api/levels/b2/path/: уроки в 4 состояниях (закрыт / доступен / в процессе / пройден).

const OFFSETS = [0, 140, 280, 140]
const DAYS = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']

function Week({ days }) {
  const set = new Set(days)
  const now = new Date()
  const monday = new Date(now)
  monday.setDate(now.getDate() - ((now.getDay() + 6) % 7))
  return (
    <div className="week">
      {DAYS.map((d, i) => {
        const date = new Date(monday)
        date.setDate(monday.getDate() + i)
        const iso = date.toISOString().slice(0, 10)
        const isToday = iso === now.toISOString().slice(0, 10)
        const on = set.has(iso)
        return (
          <div key={d} className="week-day">
            <span className={`week-dot ${on ? 'on' : isToday ? 'today' : ''}`}>{on && <Icon name="check" size={14} />}</span>
            {d}
          </div>
        )
      })}
    </div>
  )
}

export function MiniBoard() {
  const [board, setBoard] = useState(null)
  useEffect(() => {
    api.leaderboard({ limit: 3 }).then(setBoard).catch(() => setBoard({ top: [], me: null }))
  }, [])
  if (!board) return <p className="muted t-small">Загружаем…</p>
  if (!board.top.length) return <p className="muted t-small">Пока никого нет — станьте первым!</p>
  const { top, me } = board
  // Своё место вне тройки — отдельной строкой (сервер отдаёт его в me)
  // name — для аватара (инициалы ученика, а не «В» от «Вы»)
  const rows = me && me.place > 3 ? [...top, { place: me.place, name: me.name || 'Вы', points: me.points, me: true }] : top
  return (
    <div className="col" style={{ gap: 4 }}>
      {rows.map((u) => (
        <div key={u.place} className={`lb-row ${u.me ? 'me' : ''}`}>
          <span className={`lb-place ${u.place <= 3 ? 'top' : ''}`}>{u.place}</span>
          <Avatar name={u.name} size={28} />
          <span className="grow" style={{ fontWeight: u.me ? 700 : 500 }}>
            {u.me ? 'Вы' : u.name}
          </span>
          <b>{u.points.toLocaleString('ru')}</b>
        </div>
      ))}
    </div>
  )
}

/** Урок, с которого продолжать, и его текущий шаг: ссылка сразу в шаг */
function useContinue(path) {
  const cur = path?.current || null
  const { data: lesson } = useLesson(cur?.id ?? null)
  const step = lesson?.id === cur?.id ? currentStep(lesson) : null
  return { cur, step, to: cur ? (step ? stepLink(cur.id, step.id) : `/lessons/${cur.id}`) : null }
}

function ModuleCard({ module: m, cont }) {
  return (
    <section className="module-card">
      <div className="module-head">
        <span className="module-emoji" style={{ background: m.locked ? 'var(--bg)' : 'var(--brand-50)' }}>
          {m.emoji || '📘'}
        </span>
        <div className="grow">
          <span className="t-caption faint">Модуль {m.number}</span>
          <h2 className="t-h3" style={{ color: m.locked ? 'var(--ink-400)' : undefined }}>
            {m.title}
          </h2>
          <span className="t-small muted">{m.titleRu}</span>
        </div>
        <div className="module-prog">
          <span className="t-small muted">
            {m.done} / {m.lessons.length} уроков
          </span>
          <Progress value={m.lessons.length ? m.done / m.lessons.length : 0} />
        </div>
      </div>
      <div className="module-path" style={{ borderTop: '1px solid var(--line)' }}>
        {m.lessons.map((l, li) => (
          <div key={l.id} className="path-row" style={{ paddingLeft: OFFSETS[li % OFFSETS.length] }}>
            <LessonNode
              state={l.state}
              code={l.code}
              title={l.isDraft ? `${l.title} · черновик` : l.title}
              progress={l.stepsTotal ? l.stepsDone / l.stepsTotal : 0}
              to={`/lessons/${l.id}`}
            />
            {cont.cur?.id === l.id && (
              <div className="node-tip">
                <small>
                  {l.stepsTotal ? `Шаг ${l.stepsDone + 1} из ${l.stepsTotal}` : 'Следующий урок'}
                </small>
                <b>{cont.step?.title || l.title}</b>
                <Button size="m" to={cont.to} iconRight="arrow" style={{ background: '#fff', color: 'var(--brand)' }}>
                  Продолжить
                </Button>
              </div>
            )}
          </div>
        ))}
        {m.lessons.length === 0 && <span className="t-small faint">В модуле пока нет уроков</span>}
      </div>
    </section>
  )
}

export default function Home() {
  const [review, setReview] = useState(null)
  useEffect(() => {
    api.reviewSummary().then(setReview).catch(() => setReview(null))
  }, [])

  const { user } = useAuth()
  const { name, activeDays } = useProgress()
  const { data: path, error, reload } = useLevelPath()
  const cont = useContinue(path)
  const streak = streakOf(activeDays)
  const first = (name || user.name || '').split(' ')[0]
  const { cur } = cont

  return (
    <>
      <TopBar
        title={`Сәлем${first ? `, ${first}` : ''}! 👋`}
        sub={path ? `Уровень ${path.level.code} · пройдено уроков: ${path.completed} из ${path.total}` : 'Загружаем карту уровня…'}
      />
      <div className="content">
        <div className="grow">
          {error ? (
            <div className="ui-card result-card">
              <h2 className="t-h2">Не удалось загрузить карту уровня</h2>
              <p className="muted">{errorText(error)}</p>
              <Button size="l" icon="repeat" onClick={reload}>
                Повторить
              </Button>
            </div>
          ) : !path ? (
            <Spinner />
          ) : (
            <>
              {path.seesEverything && (
                <div className="info-note">
                  <Icon name="eye" size={18} /> Вы учитель или админ: все уроки открыты, черновики тоже видны.
                </div>
              )}
              {path.modules.map((m) => (
                <ModuleCard key={m.id} module={m} cont={cont} />
              ))}
              {path.modules.length === 0 && <p className="muted">На этом уровне пока нет опубликованных уроков.</p>}
            </>
          )}
        </div>

        <aside className="aside">
          {!path ? null : cur ? (
            <div className="continue-card">
              <span className="t-caption">{cur.stepsDone ? 'Продолжить урок' : 'Следующий урок'}</span>
              <div>
                <h3 className="t-h2">
                  {cur.code} · {cur.title}
                </h3>
                <span style={{ opacity: 0.85 }}>
                  {cur.stepsTotal ? `Шаг ${cur.stepsDone + 1} из ${cur.stepsTotal}` : `Модуль ${cur.module.number}`}
                  {cont.step ? ` · ${cont.step.title}` : ''}
                </span>
              </div>
              <Progress value={cur.stepsTotal ? cur.stepsDone / cur.stepsTotal : 0} light />
              <Button size="l" block to={cont.to} style={{ background: '#fff', color: 'var(--brand)' }} iconRight="arrow">
                {cur.stepsDone ? 'Продолжить' : 'Начать'}
              </Button>
            </div>
          ) : (
            <div className="continue-card">
              <span className="t-caption">Уровень пройден</span>
              <h3 className="t-h2">Керемет! Все уроки {path.level.code} пройдены 🎉</h3>
              <Button size="l" block to="/review" style={{ background: '#fff', color: 'var(--brand)' }}>
                Повторить слова
              </Button>
            </div>
          )}
          <div className="ui-card pad-20">
            <div className="card-title">
              <h3>Серия дней</h3>
              <span className="row" style={{ gap: 6 }}>
                <Icon name="flame" size={20} className="c-flame" />
                <b>{streak}</b>
              </span>
            </div>
            <Week days={activeDays} />
          </div>

          <div className="ui-card pad-20">
            <div className="card-title">
              <h3>Рейтинг</h3>
              <Link to="/rating" className="link t-small">
                Все
              </Link>
            </div>
            <MiniBoard />
          </div>

          <Link to="/review" className="ui-card pad-20 row" style={{ gap: 14 }}>
            <span className="icon-box" style={{ background: 'var(--brand-50)', color: 'var(--brand)' }}>
              <Icon name="repeat" size={20} />
            </span>
            <span className="grow">
              <b>Повторение слов</b>
              <br />
              <span className="t-small muted">
                {review?.due > 0
                  ? `Сегодня к повторению: ${review.due} ${wordsPlural(review.due)}`
                  : review?.next_due_at
                    ? `На сегодня всё · дальше ${dueLabel(review.next_due_at)}`
                    : 'Слова возвращаются, когда их пора вспомнить'}
              </span>
            </span>
            <Icon name="chevron-right" size={20} className="faint" />
          </Link>
        </aside>
      </div>
    </>
  )
}
