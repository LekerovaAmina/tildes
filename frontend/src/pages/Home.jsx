import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client.js'
import Icon from '../components/Icon.jsx'
import { TopBar } from '../components/StudentLayout.jsx'
import { Avatar, Button, LessonNode, Progress } from '../components/ui.jsx'
import { useAuth } from '../store/auth.jsx'
import { useContent } from '../store/content.jsx'
import { currentLesson, levelPath, loadCalls, STEPS, stepLink } from '../store/path.js'
import { streakOf, useProgress } from '../store/progress.jsx'

// Figma «Ученик · Главная (карта уровня)»: модули и уроки змейкой, справа — «Продолжить», серия, рейтинг.

const OFFSETS = [0, 140, 280, 140]
const DAYS = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']

function useCalls() {
  const { user } = useAuth()
  return useMemo(() => loadCalls(user.id), [user.id])
}

export function useLevelPath() {
  const { modules } = useContent()
  const progress = useProgress()
  const calls = useCalls()
  return useMemo(() => levelPath(modules, progress, calls), [modules, progress, calls])
}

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
    api.leaderboard().then(setBoard).catch(() => setBoard([]))
  }, [])
  if (!board) return <p className="muted t-small">Загружаем…</p>
  if (!board.length) return <p className="muted t-small">Пока никого нет — станьте первым!</p>
  const me = board.find((u) => u.me)
  const top = board.slice(0, 3)
  const rows = me && me.place > 3 ? [...top, me] : top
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

export default function Home() {
  const { user } = useAuth()
  const { name, activeDays } = useProgress()
  const path = useLevelPath()
  const cur = currentLesson(path)
  const streak = streakOf(activeDays)
  const doneLessons = path.filter((p) => p.state === 'done').length
  const first = (name || user.name || '').split(' ')[0]

  return (
    <>
      <TopBar title={`Сәлем${first ? `, ${first}` : ''}! 👋`} sub={`Уровень B2 · пройдено уроков: ${doneLessons} из ${path.length}`} />
      <div className="content">
        <div className="grow">
          {path.map((p) => {
            const { m } = p
            return (
              <section key={m.id} className="module-card">
                <div className="module-head">
                  <span className="module-emoji" style={{ background: p.locked ? 'var(--bg)' : 'var(--brand-50)' }}>
                    {m.emoji || '📘'}
                  </span>
                  <div className="grow">
                    <span className="t-caption faint">Модуль {m.number}</span>
                    <h2 className="t-h3" style={{ color: p.locked ? 'var(--ink-400)' : undefined }}>
                      {m.title}
                    </h2>
                    <span className="t-small muted">{m.titleRu}</span>
                  </div>
                  <div className="module-prog">
                    <span className="t-small muted">
                      {p.doneCount} / {STEPS.length} шагов
                    </span>
                    <Progress value={p.doneCount / STEPS.length} />
                  </div>
                </div>
                {!p.locked && (
                  <div className="module-path" style={{ borderTop: '1px solid var(--line)' }}>
                    {p.lessons.map((l, li) => (
                      <div key={l.key} className="path-row" style={{ paddingLeft: OFFSETS[li % OFFSETS.length] }}>
                        <LessonNode
                          state={l.state}
                          code={l.code}
                          title={l.title}
                          progress={l.progress}
                          to={l.playable && l.state !== 'locked' ? `/lessons/${m.id}` : undefined}
                        />
                        {l.playable && cur === p && l.current && (
                          <div className="node-tip">
                            <small>
                              Шаг {l.stepIndex + 1} из {STEPS.length}
                            </small>
                            <b>{l.current.title}</b>
                            <Button size="m" to={stepLink(m.id, l.current.id)} iconRight="arrow" style={{ background: '#fff', color: 'var(--brand)' }}>
                              Продолжить
                            </Button>
                          </div>
                        )}
                      </div>
                    ))}
                    {p.lessons.length > 1 && <span className="t-small faint" style={{ marginTop: 8 }}>Уроки «скоро» откроются, когда их заполнят в конструкторе уроков</span>}
                  </div>
                )}
              </section>
            )
          })}
        </div>

        <aside className="aside">
          {cur ? (
            <div className="continue-card">
              <span className="t-caption">Продолжить урок</span>
              <div>
                <h3 className="t-h2">
                  {cur.m.number}.1 · {cur.m.title}
                </h3>
                <span style={{ opacity: 0.85 }}>
                  Шаг {cur.doneCount + 1} из {STEPS.length} · {cur.steps.find((s) => s.state === 'current')?.title}
                </span>
              </div>
              <Progress value={cur.doneCount / STEPS.length} light />
              <Button size="l" block to={`/lessons/${cur.m.id}`} style={{ background: '#fff', color: 'var(--brand)' }} iconRight="arrow">
                Продолжить
              </Button>
            </div>
          ) : (
            <div className="continue-card">
              <span className="t-caption">Уровень пройден</span>
              <h3 className="t-h2">Керемет! Все уроки B2 пройдены 🎉</h3>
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
              <span className="t-small muted">Трудные слова возвращаются чаще</span>
            </span>
            <Icon name="chevron-right" size={20} className="faint" />
          </Link>
        </aside>
      </div>
    </>
  )
}
