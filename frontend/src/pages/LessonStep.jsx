import { useState } from 'react'
import { Navigate, useNavigate, useParams } from 'react-router-dom'
import { api, errorText } from '../api/client.js'
import Icon from '../components/Icon.jsx'
import { Button, Spinner } from '../components/ui.jsx'
import { POINTS, useProgress } from '../store/progress.jsx'
import { CardSession } from './CardSession.jsx'
import { LessonError, Player, useLessonFromRoute } from './Lesson.jsx'

// Шаги урока (lesson_blocks): слова, карточки, грамматика, текст, тест — в порядке, заданном в конструкторе.
// «Готово» в шаге → POST /api/lessons/{id}/steps/{block_id}/complete/ → назад на страницу урока с отметкой.
// Звонок — отдельная страница (Call.jsx).

/** Завершить шаг: { finish, busy, error } */
function useFinish(lesson, step) {
  const navigate = useNavigate()
  const { reloadProgress } = useProgress()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const finish = async () => {
    setBusy(true)
    setError('')
    try {
      const res = await api.completeStep(lesson.id, step.id)
      reloadProgress() // серия дней — шаг засчитывает день занятий
      navigate(`/lessons/${lesson.id}`, { state: { done: step.id, lessonCompleted: res.lesson_completed } })
    } catch (e) {
      setError(errorText(e))
      setBusy(false)
    }
  }
  return { finish, busy, error }
}

/** Низ шага: ошибка и кнопка «Готово» */
function Foot({ done, label, children }) {
  return (
    <>
      {done.error && <p className="error-text">{done.error}</p>}
      <div className="player-foot">
        {children}
        {label && (
          <Button size="l" iconRight="arrow" disabled={done.busy} onClick={done.finish}>
            {done.busy ? 'Сохраняем…' : label}
          </Button>
        )}
      </div>
    </>
  )
}

function Words({ lesson, step }) {
  const done = useFinish(lesson, step)
  return (
    <Player lesson={lesson} stepId={step.id} title={step.title}>
      <div>
        <h1 className="t-h1">Новые слова</h1>
        <p className="muted">Прочитайте слова и перевод. Потом закрепим их на карточках.</p>
      </div>
      <div className="ui-card pad-0">
        <div className="word-row" style={{ background: 'var(--subtle)', borderRadius: '16px 16px 0 0' }}>
          <span className="t-caption muted">Қазақша</span>
          <span className="t-caption muted">По-русски</span>
        </div>
        {lesson.words.map((w) => (
          <div key={w.id} className="word-row">
            <b>{w.kz}</b>
            <span className="muted">{w.ru}</span>
          </div>
        ))}
      </div>
      <Foot done={done} label="Я прочитал(а), готово" />
    </Player>
  )
}

function Grammar({ lesson, step }) {
  const g = lesson.grammar
  const done = useFinish(lesson, step)
  return (
    <Player lesson={lesson} stepId={step.id} title={step.title}>
      {g ? (
        <>
          <div>
            <span className="t-caption c-brand">Правило</span>
            <h1 className="t-h1">{g.title}</h1>
            {g.titleRu && <p className="muted">{g.titleRu}</p>}
          </div>
          {g.explanation && (
            <div className="ui-card" style={{ background: 'var(--brand-50)', borderColor: 'var(--brand-100)' }}>
              {String(g.explanation)
                .split('\n')
                .filter(Boolean)
                .map((p, i) => (
                  <p key={i} style={{ marginTop: i ? 10 : 0 }}>
                    {p}
                  </p>
                ))}
            </div>
          )}
          {g.table?.length > 0 && (
            <div className="ui-card pad-0 g-table">
              {g.table.map((r, i) => (
                <div key={i} className="g-row">
                  {(Array.isArray(r) ? r : Object.values(r)).map((c, j) => (
                    <span key={j} className={j === 0 ? 'g-form' : j === 1 ? 'muted' : ''}>
                      {c}
                    </span>
                  ))}
                </div>
              ))}
            </div>
          )}
          {g.examples?.length > 0 && (
            <div className="col" style={{ gap: 10 }}>
              <h3 className="t-h3">Примеры</h3>
              {g.examples.map((e, i) => {
                // API отдаёт пары [kz, ru]; строка и объект {kz, ru} — старые форматы
                const [kz, ru] = Array.isArray(e)
                  ? e
                  : typeof e === 'string'
                    ? [e, '']
                    : [e.kz || e.text, e.ru || e.translation]
                return (
                  <div key={i} className="example">
                    <b>{kz}</b>
                    {ru && <span className="muted">{ru}</span>}
                  </div>
                )
              })}
            </div>
          )}
        </>
      ) : (
        <p className="muted">В этом уроке нет грамматики.</p>
      )}
      <Foot done={done} label="Понятно, готово" />
    </Player>
  )
}

function Cards({ lesson, step }) {
  const done = useFinish(lesson, step)
  if (lesson.words.length === 0) {
    return (
      <Player lesson={lesson} stepId={step.id} title={step.title}>
        <p className="muted">В этом уроке нет карточек.</p>
        <Foot done={done} label="Дальше" />
      </Player>
    )
  }
  // Карточки: баллы и статистика слов — как раньше (cards/answer, cards/complete по модулю урока)
  const module = { id: lesson.module.id, title: lesson.title, words: lesson.words }
  return <CardSession module={module} lesson={lesson} stepId={step.id} onDone={done.finish} doneBusy={done.busy} doneError={done.error} />
}

function Text({ lesson, step }) {
  const done = useFinish(lesson, step)
  const hasQuiz = lesson.steps.some((s) => s.type === 'quiz') && lesson.questions.length > 0
  return (
    <Player lesson={lesson} stepId={step.id} title={step.title}>
      <div className="ui-card reading">
        <span className="t-caption c-brand">Оқылым</span>
        <h1 className="t-h1" style={{ marginTop: 4 }}>
          {lesson.text?.title || lesson.title}
        </h1>
        {(lesson.text?.paragraphs || []).map((p, i) => (
          <p key={i}>{p}</p>
        ))}
      </div>
      {hasQuiz && (
        <div className="info-note">
          <Icon name="question" size={18} />
          <span>Потом — тест из {lesson.questions.length} вопросов по тексту. Можно вернуться к тексту в любой момент.</span>
        </div>
      )}
      <Foot done={done} label="Прочитал(а), готово" />
    </Player>
  )
}

const LETTERS = 'ABCDEFGH'

function Quiz({ lesson, step }) {
  const m = lesson.module // тест проверяется по модулю урока (POST /api/modules/{id}/quiz/) — баллы как раньше
  const { questions } = lesson
  const { quizBest, submitQuiz } = useProgress()
  const done = useFinish(lesson, step)
  const [answers, setAnswers] = useState({})
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const all = questions.every((q) => answers[q.id] != null)

  const send = async () => {
    setBusy(true)
    setError('')
    try {
      // сервер ждёт список индексов в порядке вопросов
      setResult(await submitQuiz(m.id, questions.map((q) => answers[q.id] ?? null)))
      window.scrollTo({ top: 0, behavior: 'smooth' })
    } catch {
      setError('Не удалось проверить — нет связи с сервером')
    } finally {
      setBusy(false)
    }
  }

  const resFor = (q) => result?.results?.find((x) => String(x.question_id) === String(q.id))

  return (
    <Player lesson={lesson} stepId={step.id} title={step.title} sub={`${Object.keys(answers).length} из ${questions.length} отвечено`}>
      <div>
        <h1 className="t-h1">Проверим понимание</h1>
        <p className="muted">
          По тексту «{lesson.text?.title || lesson.title}». +{POINTS.quizCorrect} баллов за каждый новый правильный ответ.
          {quizBest[m.id] != null && ` Лучший результат: ${quizBest[m.id]}/${questions.length}.`}
        </p>
      </div>
      {result && (
        <div className={`quiz-result ${result.correct === result.total ? 'perfect' : ''}`}>
          <Icon name={result.correct === result.total ? 'trophy' : 'check'} size={28} className={result.correct === result.total ? 'c-green' : 'c-brand'} />
          <div className="grow">
            <b>
              {result.correct} из {result.total}
            </b>
            <div className="t-small muted">{result.gained ? `+${result.gained} баллов` : 'Новых баллов нет — лучший результат уже засчитан'}</div>
          </div>
        </div>
      )}
      {questions.map((q, qi) => {
        const r = resFor(q)
        return (
          <div key={q.id} className="ui-card question">
            <div className="q-text">
              <span className="q-num">{qi + 1}</span>
              <span>{q.q}</span>
            </div>
            <div className="options">
              {q.options.map((o, oi) => {
                const chosen = answers[q.id] === oi
                let cls = chosen ? 'chosen' : ''
                if (r) {
                  if (r.correct_answer != null) cls = oi === r.correct_answer ? 'right' : chosen ? 'wrong' : 'dim'
                  else if (chosen) cls = r.is_correct ? 'right' : 'wrong'
                  else cls = 'dim'
                }
                return (
                  <button key={oi} className={`option ${cls}`} disabled={!!result} onClick={() => setAnswers((a) => ({ ...a, [q.id]: oi }))}>
                    <span className="opt-letter">{LETTERS[oi]}</span>
                    <span>{typeof o === 'string' ? o : o.text}</span>
                    {cls === 'right' && <Icon name="check" size={18} className="opt-mark c-green" />}
                    {cls === 'wrong' && <Icon name="x" size={18} className="opt-mark c-red" />}
                  </button>
                )
              })}
            </div>
          </div>
        )
      })}
      {error && <p className="error-text">{error}</p>}
      {done.error && <p className="error-text">{done.error}</p>}
      <div className="player-foot">
        {result ? (
          <>
            <Button
              kind="secondary"
              size="l"
              icon="repeat"
              onClick={() => {
                setResult(null)
                setAnswers({})
              }}
            >
              Пройти ещё раз
            </Button>
            <Button size="l" iconRight="arrow" disabled={done.busy} onClick={done.finish}>
              {done.busy ? 'Сохраняем…' : 'Готово'}
            </Button>
          </>
        ) : (
          <Button size="l" disabled={!all || busy} onClick={send}>
            {busy ? 'Проверяем…' : 'Проверить ответы'}
          </Button>
        )}
        {questions.length === 0 && (
          <Button size="l" iconRight="arrow" disabled={done.busy} onClick={done.finish}>
            Вопросов нет — дальше
          </Button>
        )}
      </div>
    </Player>
  )
}

const VIEWS = { words: Words, grammar: Grammar, cards: Cards, text: Text, quiz: Quiz }

export default function LessonStep() {
  const { step: stepId } = useParams()
  const { data: lesson, error, reload } = useLessonFromRoute()
  if (error) return <LessonError error={error} onRetry={reload} />
  if (!lesson) return <Spinner />
  const step = lesson.steps.find((s) => String(s.id) === stepId)
  const View = step && VIEWS[step.type]
  // Нет такого шага или он ещё закрыт (предыдущий не пройден) — на страницу урока
  if (!View || step.state === 'locked') return <Navigate to={`/lessons/${lesson.id}`} replace />
  return <View key={step.id} lesson={lesson} step={step} />
}
