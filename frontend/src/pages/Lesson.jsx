import { useMemo } from 'react'
import { Navigate, useLocation, useNavigate, useParams } from 'react-router-dom'
import { errorText } from '../api/client.js'
import Icon from '../components/Icon.jsx'
import { TopBar } from '../components/StudentLayout.jsx'
import { Button, Progress, Spinner, StepItem } from '../components/ui.jsx'
import { useAuth } from '../store/auth.jsx'
import { CALL, callState, currentStep, loadCalls, stepLink, stepMeta, useLesson } from '../store/path.js'
import { useProgress } from '../store/progress.jsx'

// Figma «Ученик · Урок (шаги)»: шаги идут строго по порядку, следующий открывается после предыдущего.
// Данные — GET /api/lessons/{id}/. После шага ученик возвращается сюда с отметкой (location.state.done).

/** Урок из адреса /lessons/:id/… */
export function useLessonFromRoute() {
  const { id } = useParams()
  return useLesson(id)
}

/** Ошибка загрузки урока: закрыт (403) → экран «закрыт», нет такого (404) → на карту */
export function LessonError({ error, onRetry }) {
  if (error?.status === 404) return <Navigate to="/home" replace />
  const locked = error?.status === 403
  return (
    <div className="content">
      <div className="grow">
        <div className="ui-card result-card">
          <div style={{ fontSize: 48 }}>{locked ? '🔒' : '⚠️'}</div>
          <h1 className="t-h1">{locked ? 'Урок пока закрыт' : 'Не удалось загрузить урок'}</h1>
          <p className="muted">{locked ? 'Он откроется, когда вы пройдёте предыдущий урок.' : errorText(error)}</p>
          <div className="row" style={{ justifyContent: 'center', flexWrap: 'wrap' }}>
            <Button size="l" to="/home">
              К карте уровня
            </Button>
            {!locked && onRetry && (
              <Button kind="secondary" size="l" icon="repeat" onClick={onRetry}>
                Повторить
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

/** Плеер шага: шапка с крестиком (назад к уроку), сегменты шагов, баллы. lesson = null — режим «Повторение». */
export function Player({ lesson, stepId, title, sub, right, children, narrow, wide }) {
  const navigate = useNavigate()
  const { points } = useProgress()
  const steps = lesson?.steps || []
  const idx = steps.findIndex((s) => String(s.id) === String(stepId))
  return (
    <div className="player">
      <header className="player-head">
        <button className="icon-btn" onClick={() => navigate(lesson ? `/lessons/${lesson.id}` : '/home')} aria-label="Закрыть">
          <Icon name="x" size={20} />
        </button>
        <div className="player-mid">
          <div className="row-between">
            <b>{title}</b>
            <span className="t-small muted">{sub || (idx >= 0 ? `Шаг ${idx + 1} из ${steps.length}` : '')}</span>
          </div>
          {steps.length > 0 && (
            <div className="player-segs">
              {steps.map((s, i) => (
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

/** Отметка после возврата из шага: «Шаг пройден» или «Урок пройден» со ссылкой на следующий */
function DoneBanner({ mark, lesson }) {
  if (!mark) return null
  const step = lesson.steps.find((s) => s.id === mark.done)
  if (mark.lessonCompleted) {
    const next = lesson.nextLesson
    return (
      <div className="ui-card done-banner is-lesson" role="status">
        <span className="done-banner-icon">🎉</span>
        <div className="grow">
          <b>Урок {lesson.code} пройден!</b>
          <div className="t-small muted">
            {next ? `Открыт следующий урок ${next.code} · ${next.title}` : 'Это был последний урок уровня — керемет!'}
          </div>
        </div>
        {next && next.status !== 'locked' && (
          <Button size="m" to={`/lessons/${next.id}`} iconRight="arrow">
            Следующий урок
          </Button>
        )}
      </div>
    )
  }
  return (
    <div className="ui-card done-banner" role="status">
      <span className="done-banner-icon c-green">
        <Icon name="check" size={20} />
      </span>
      <div className="grow">
        <b>Шаг «{step?.short || 'урока'}» пройден</b>
        <div className="t-small muted">{currentStep(lesson) ? `Дальше: ${currentStep(lesson).title}` : 'Все шаги урока пройдены'}</div>
      </div>
    </div>
  )
}

export default function Lesson() {
  const { data: lesson, error, reload } = useLessonFromRoute()
  const { state: mark } = useLocation()
  const { user } = useAuth()
  const { quizBest } = useProgress()
  const calls = useMemo(() => loadCalls(user.id), [user.id])

  if (error) return <LessonError error={error} onRetry={reload} />
  if (!lesson) return <Spinner />

  const { steps, module: m } = lesson
  const done = steps.filter((s) => s.state === 'done').length
  const cur = currentStep(lesson)
  const call = { ...CALL, state: callState(lesson, calls) }

  return (
    <>
      <TopBar title={`Урок ${lesson.code}`} sub={`Модуль ${m.number} · ${m.title}`} back="/home" />
      <div className="content">
        <div className="grow">
          <DoneBanner mark={mark} lesson={lesson} />
          <div className="ui-card lesson-hero">
            <span className="module-emoji" style={{ background: 'var(--brand-50)' }}>
              📘
            </span>
            <div className="grow">
              <h2 className="t-h1">{lesson.title}</h2>
              <span className="muted">{lesson.titleRu || m.titleRu}</span>
            </div>
            <div className="lesson-hero-prog">
              <span className="t-small muted">
                {done} из {steps.length} шагов
              </span>
              <Progress value={steps.length ? done / steps.length : 1} />
            </div>
          </div>
          {lesson.isDraft && (
            <div className="info-note">
              <Icon name="eye" size={18} /> Черновик — ученики этот урок не видят
            </div>
          )}
          {steps.length === 0 ? (
            <div className="ui-card result-card">
              <h2 className="t-h2">В уроке пока нет шагов</h2>
              <p className="muted">Материал этой темы — в первом уроке модуля. Урок засчитан, можно идти дальше.</p>
              <Button size="l" to={lesson.nextLesson ? `/lessons/${lesson.nextLesson.id}` : '/home'} iconRight="arrow">
                {lesson.nextLesson ? `Дальше: урок ${lesson.nextLesson.code}` : 'К карте'}
              </Button>
            </div>
          ) : (
            <div className="col" style={{ gap: 10 }}>
              {[...steps, call].map((s, i) => (
                <StepItem
                  key={s.id}
                  state={s.state}
                  icon={s.state === 'done' ? 'check' : s.icon}
                  title={s.id === 'call' ? s.title : `${i + 1}. ${s.title}`}
                  meta={stepMeta(s, lesson, quizBest)}
                  to={s.state !== 'locked' ? stepLink(lesson.id, s.id) : undefined}
                  highlight={mark?.done === s.id}
                />
              ))}
            </div>
          )}
        </div>
        <aside className="aside">
          <div className="ui-card pad-20 col" style={{ gap: 14 }}>
            <h3 className="t-h3">Об уроке</h3>
            <div className="lesson-info-row">
              <Icon name="book" size={18} />
              <span>
                <b>{lesson.words.length} слов</b>
                <br />
                <span className="t-small muted">из модуля «{m.title}»</span>
              </span>
            </div>
            <div className="lesson-info-row">
              <Icon name="grammar" size={18} />
              <span>
                <b>Грамматика</b>
                <br />
                <span className="t-small muted">{lesson.grammar?.title || '—'}</span>
              </span>
            </div>
            <div className="lesson-info-row">
              <Icon name="clock" size={18} />
              <span>
                <b>≈ {Math.max(5, steps.length * 5)} минут</b>
                <br />
                <span className="t-small muted">можно проходить частями</span>
              </span>
            </div>
            {cur ? (
              <Button size="l" block to={stepLink(lesson.id, cur.id)} iconRight="arrow">
                {done ? 'Продолжить' : 'Начать урок'}
              </Button>
            ) : call.state === 'current' ? (
              <Button size="l" block to={stepLink(lesson.id, 'call')} icon="phone">
                Позвонить персонажу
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
