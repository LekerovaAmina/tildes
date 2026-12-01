import { Navigate, useNavigate, useParams } from 'react-router-dom'
import Icon from '../components/Icon.jsx'
import { TopBar } from '../components/StudentLayout.jsx'
import { Button, Progress, StepItem } from '../components/ui.jsx'
import { STEPS, stepLink, stepMeta } from '../store/path.js'
import { useProgress } from '../store/progress.jsx'
import { useLevelPath } from './Home.jsx'

// Figma «Ученик · Урок (шаги)»: шаги идут строго по порядку, следующий открывается после предыдущего.

export function useLessonEntry() {
  const { id } = useParams()
  const path = useLevelPath()
  const entry = path.find((p) => String(p.m.id) === String(id))
  return entry
}

/** Плеер шага: шапка с крестиком, сегменты шагов, баллы */
export function Player({ entry, stepId, title, sub, right, children, narrow, wide }) {
  const navigate = useNavigate()
  const { points } = useProgress()
  const idx = STEPS.findIndex((s) => s.id === stepId)
  return (
    <div className="player">
      <header className="player-head">
        <button className="icon-btn" onClick={() => navigate(entry ? `/lessons/${entry.m.id}` : '/home')} aria-label="Закрыть">
          <Icon name="x" size={20} />
        </button>
        <div className="player-mid">
          <div className="row-between">
            <b>{title}</b>
            <span className="t-small muted">{sub || (idx >= 0 ? `Шаг ${idx + 1} из ${STEPS.length}` : '')}</span>
          </div>
          {entry && (
            <div className="player-segs">
              {entry.steps.map((s, i) => (
                <i key={s.id} className={i === idx ? 'now' : s.state === 'done' ? 'done' : ''} />
              ))}
            </div>
          )}
        </div>
        {right}
        <span className="chip">
          <Icon name="star" size={18} className="c-gold" /> {points.toLocaleString('ru')}
        </span>
      </header>
      <div className="player-body">
        <div className={`player-col ${narrow ? 'narrow' : ''} ${wide ? 'wide' : ''}`}>{children}</div>
      </div>
    </div>
  )
}

export default function Lesson() {
  const entry = useLessonEntry()
  const progress = useProgress()
  if (!entry || entry.locked) return <Navigate to="/home" replace />
  const { m, steps, doneCount } = entry
  const cur = steps.find((s) => s.state === 'current')

  return (
    <>
      <TopBar title={`Урок ${m.number}.1`} sub={`Модуль ${m.number} · ${m.title}`} back="/home" />
      <div className="content">
        <div className="grow">
          <div className="ui-card lesson-hero">
            <span className="module-emoji" style={{ background: 'var(--brand-50)' }}>
              {m.emoji || '📘'}
            </span>
            <div className="grow">
              <h2 className="t-h1">{m.title}</h2>
              <span className="muted">{m.titleRu}</span>
            </div>
            <div className="lesson-hero-prog">
              <span className="t-small muted">
                {doneCount} из {STEPS.length} шагов
              </span>
              <Progress value={doneCount / STEPS.length} />
            </div>
          </div>
          <div className="col" style={{ gap: 10 }}>
            {steps.map((s, i) => (
              <StepItem
                key={s.id}
                state={s.state}
                icon={s.state === 'done' ? 'check' : s.icon}
                title={`${i + 1}. ${s.title}`}
                meta={stepMeta(s, m, progress)}
                to={s.state !== 'locked' ? stepLink(m.id, s.id) : undefined}
              />
            ))}
          </div>
        </div>
        <aside className="aside">
          <div className="ui-card pad-20 col" style={{ gap: 14 }}>
            <h3 className="t-h3">Об уроке</h3>
            <div className="lesson-info-row">
              <Icon name="book" size={18} />
              <span>
                <b>{m.words.length} слов</b>
                <br />
                <span className="t-small muted">из модуля «{m.title}»</span>
              </span>
            </div>
            <div className="lesson-info-row">
              <Icon name="grammar" size={18} />
              <span>
                <b>Грамматика</b>
                <br />
                <span className="t-small muted">{m.grammar?.title || '—'}</span>
              </span>
            </div>
            <div className="lesson-info-row">
              <Icon name="clock" size={18} />
              <span>
                <b>≈ 25 минут</b>
                <br />
                <span className="t-small muted">можно проходить частями</span>
              </span>
            </div>
            {cur ? (
              <Button size="l" block to={stepLink(m.id, cur.id)} iconRight="arrow">
                {doneCount ? 'Продолжить' : 'Начать урок'}
              </Button>
            ) : (
              <Button size="l" block to="/home">
                Урок пройден · к карте
              </Button>
            )}
          </div>
          <div className="ui-card pad-20 col" style={{ gap: 10 }}>
            <h3 className="t-h3">Баллы за урок</h3>
            {[
              ['Слово «Я выучил»', '+10'],
              ['Тема карточек впервые', '+30'],
              ['Правильный ответ в тесте', '+5'],
              ['Звонок', '+20'],
            ].map(([a, b]) => (
              <div key={a} className="row-between">
                <span className="muted">{a}</span>
                <b className="c-brand">{b}</b>
              </div>
            ))}
          </div>
        </aside>
      </div>
    </>
  )
}
