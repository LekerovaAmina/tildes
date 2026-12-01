import { useState } from 'react'
import { Navigate, useNavigate, useParams } from 'react-router-dom'
import Icon from '../components/Icon.jsx'
import { Button } from '../components/ui.jsx'
import { STEPS, stepLink } from '../store/path.js'
import { POINTS, useProgress } from '../store/progress.jsx'
import { CardSession } from './CardSession.jsx'
import { Player, useLessonEntry } from './Lesson.jsx'

// Шаги урока: Слова → Грамматика → Карточки → Текст → Тест (звонок — отдельная страница).

function useNext(entry, stepId) {
  const navigate = useNavigate()
  const i = STEPS.findIndex((s) => s.id === stepId)
  const next = STEPS[i + 1]
  return () => navigate(next ? stepLink(entry.m.id, next.id) : `/lessons/${entry.m.id}`)
}

function Words({ entry }) {
  const { m } = entry
  const { markRead } = useProgress()
  const next = useNext(entry, 'words')
  return (
    <Player entry={entry} stepId="words" title="Слова: знакомство">
      <div>
        <h1 className="t-h1">Новые слова</h1>
        <p className="muted">Прочитайте слова и перевод. Потом закрепим их на карточках.</p>
      </div>
      <div className="ui-card pad-0">
        <div className="word-row" style={{ background: 'var(--subtle)', borderRadius: '16px 16px 0 0' }}>
          <span className="t-caption muted">Қазақша</span>
          <span className="t-caption muted">По-русски</span>
        </div>
        {m.words.map((w) => (
          <div key={w.id} className="word-row">
            <b>{w.kz}</b>
            <span className="muted">{w.ru}</span>
          </div>
        ))}
      </div>
      <div className="player-foot">
        <Button
          size="l"
          iconRight="arrow"
          onClick={() => {
            markRead(m.id, 'words')
            next()
          }}
        >
          Я прочитал(а), дальше
        </Button>
      </div>
    </Player>
  )
}

function Grammar({ entry }) {
  const { m } = entry
  const g = m.grammar
  const { markRead } = useProgress()
  const next = useNext(entry, 'grammar')
  return (
    <Player entry={entry} stepId="grammar" title="Грамматика">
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
                const kz = typeof e === 'string' ? e : e.kz || e.text
                const ru = typeof e === 'string' ? '' : e.ru || e.translation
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
      <div className="player-foot">
        <Button
          size="l"
          iconRight="arrow"
          onClick={() => {
            markRead(m.id, 'grammar')
            next()
          }}
        >
          Понятно, дальше
        </Button>
      </div>
    </Player>
  )
}

function Cards({ entry }) {
  const next = useNext(entry, 'cards')
  return <CardSession module={entry.m} entry={entry} onDone={next} />
}

function Text({ entry }) {
  const { m } = entry
  const { markRead } = useProgress()
  const next = useNext(entry, 'text')
  return (
    <Player entry={entry} stepId="text" title="Текст">
      <div className="ui-card reading">
        <span className="t-caption c-brand">Оқылым</span>
        <h1 className="t-h1" style={{ marginTop: 4 }}>
          {m.text?.title || m.title}
        </h1>
        {(m.text?.paragraphs || []).map((p, i) => (
          <p key={i}>{p}</p>
        ))}
      </div>
      <div className="info-note">
        <Icon name="question" size={18} />
        <span>После текста — тест из {m.questions.length} вопросов. Можно вернуться к тексту в любой момент.</span>
      </div>
      <div className="player-foot">
        <Button
          size="l"
          iconRight="arrow"
          onClick={() => {
            markRead(m.id, 'text')
            next()
          }}
        >
          Прочитал(а), к тесту
        </Button>
      </div>
    </Player>
  )
}

const LETTERS = 'ABCDEFGH'

function Quiz({ entry }) {
  const { m } = entry
  const { quizBest, submitQuiz } = useProgress()
  const next = useNext(entry, 'quiz')
  const [answers, setAnswers] = useState({})
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const all = m.questions.every((q) => answers[q.id] != null)

  const send = async () => {
    setBusy(true)
    setError('')
    try {
      // сервер ждёт список индексов в порядке вопросов
      setResult(await submitQuiz(m.id, m.questions.map((q) => answers[q.id] ?? null)))
      window.scrollTo({ top: 0, behavior: 'smooth' })
    } catch {
      setError('Не удалось проверить — нет связи с сервером')
    } finally {
      setBusy(false)
    }
  }

  const resFor = (q) => result?.results?.find((x) => String(x.question_id) === String(q.id))

  return (
    <Player entry={entry} stepId="quiz" title="Тест" sub={`${Object.keys(answers).length} из ${m.questions.length} отвечено`}>
      <div>
        <h1 className="t-h1">Проверим понимание</h1>
        <p className="muted">
          По тексту «{m.text?.title || m.title}». +{POINTS.quizCorrect} баллов за каждый новый правильный ответ.
          {quizBest[m.id] != null && ` Лучший результат: ${quizBest[m.id]}/${m.questions.length}.`}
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
      {m.questions.map((q, qi) => {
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
            <Button size="l" iconRight="arrow" onClick={next}>
              К звонку
            </Button>
          </>
        ) : (
          <Button size="l" disabled={!all || busy} onClick={send}>
            {busy ? 'Проверяем…' : 'Проверить ответы'}
          </Button>
        )}
      </div>
    </Player>
  )
}

const VIEWS = { words: Words, grammar: Grammar, cards: Cards, text: Text, quiz: Quiz }

export default function LessonStep() {
  const { step } = useParams()
  const entry = useLessonEntry()
  if (!entry || entry.locked) return <Navigate to="/home" replace />
  const View = VIEWS[step]
  if (!View) return <Navigate to={`/lessons/${entry.m.id}`} replace />
  const s = entry.steps.find((x) => x.id === step)
  if (s?.state === 'locked') return <Navigate to={`/lessons/${entry.m.id}`} replace />
  return <View entry={entry} />
}
