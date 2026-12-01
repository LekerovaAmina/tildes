import { useEffect, useRef, useState } from 'react'
import { Link, Navigate, useNavigate, useParams } from 'react-router-dom'
import Icon from '../components/Icon.jsx'
import { TopBar } from '../components/StudentLayout.jsx'
import { Badge, Button, DemoNote, Progress } from '../components/ui.jsx'
import { useAuth } from '../store/auth.jsx'
import { useContent } from '../store/content.jsx'
import { CHARACTER, DEMO_REPORT, scenarioFor } from '../store/demo.js'
import { loadCalls, saveCall } from '../store/path.js'
import { Player, useLessonEntry } from './Lesson.jsx'

// Figma «Ученик · Звонок с персонажем» и «Разбор звонка».
// Запись голоса работает в браузере (MediaRecorder), но на сервер пока не уходит:
// API звонков и распознавание речи — задачи 17–20 в плане. Разбор — демо-пример.

const BARS = 28

function Wave({ rec }) {
  return (
    <div className={`wave ${rec ? 'rec' : ''}`} aria-hidden>
      {Array.from({ length: BARS }, (_, i) => (
        <i key={i} style={{ height: 10 + ((i * 37) % 40), animationDelay: `${(i % 7) * 0.08}s` }} />
      ))}
    </div>
  )
}

const fmt = (s) => `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`

export function CallPage() {
  const entry = useLessonEntry()
  const { user } = useAuth()
  const navigate = useNavigate()
  const [i, setI] = useState(0)
  const [phase, setPhase] = useState('speaking') // speaking | ready | rec | recorded
  const [answers, setAnswers] = useState([])
  const [seconds, setSeconds] = useState(0)
  const [showRu, setShowRu] = useState(false)
  const [micError, setMicError] = useState('')
  const recRef = useRef(null)
  const chunks = useRef([])
  const [audioUrl, setAudioUrl] = useState(null)

  const scenario = entry ? scenarioFor(entry.m) : []
  const q = scenario[i]

  // таймер звонка
  useEffect(() => {
    const t = setInterval(() => setSeconds((s) => s + 1), 1000)
    return () => clearInterval(t)
  }, [])

  // персонаж «говорит» ~1.6 с, потом можно отвечать
  useEffect(() => {
    setPhase('speaking')
    setAudioUrl(null)
    const t = setTimeout(() => setPhase('ready'), 1600)
    return () => clearTimeout(t)
  }, [i])

  useEffect(() => () => recRef.current?.stream?.getTracks().forEach((t) => t.stop()), [])

  if (!entry || entry.locked) return <Navigate to="/home" replace />
  const quizDone = entry.steps.find((s) => s.id === 'quiz')?.state === 'done'
  if (!quizDone && !entry.steps.find((s) => s.id === 'call' && s.state !== 'locked')) return <Navigate to={`/lessons/${entry.m.id}`} replace />

  const startRec = async () => {
    setMicError('')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const rec = new MediaRecorder(stream)
      chunks.current = []
      rec.ondataavailable = (e) => chunks.current.push(e.data)
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop())
        setAudioUrl(URL.createObjectURL(new Blob(chunks.current, { type: rec.mimeType })))
        setPhase('recorded')
      }
      rec.start()
      recRef.current = rec
      setPhase('rec')
    } catch {
      setMicError('Нет доступа к микрофону — разрешите его в браузере. Можно продолжить без записи.')
      setPhase('recorded')
    }
  }
  const stopRec = () => recRef.current?.state === 'recording' && recRef.current.stop()

  const next = () => {
    const list = [...answers, { q: q.kz, recorded: !!audioUrl }]
    setAnswers(list)
    setShowRu(false)
    if (i + 1 < scenario.length) setI(i + 1)
    else {
      saveCall(user.id, entry.m.id, list.length)
      navigate(`/lessons/${entry.m.id}/call/report`, { replace: true })
    }
  }

  return (
    <Player
      entry={entry}
      stepId="call"
      wide
      title={`Звонок · ${CHARACTER.name}`}
      sub={`Вопрос ${i + 1} из ${scenario.length}`}
      right={
        <span className="chip hide-mobile">
          <span className="live-dot" /> {fmt(seconds)}
        </span>
      }
    >
      <div className="call-wrap">
        <div className="call-card">
          <div className={`char-ring ${phase === 'speaking' ? 'speaking' : ''}`}>
            <span>{CHARACTER.letter}</span>
          </div>
          <div style={{ textAlign: 'center' }}>
            <b className="t-h3">{CHARACTER.name}</b>
            <div className="t-small muted">{phase === 'speaking' ? 'говорит…' : phase === 'rec' ? 'слушает вас' : CHARACTER.note}</div>
          </div>
          <div className="call-q">
            <Badge tone={q.type === 'read_aloud' ? 'blue' : 'violet'}>{q.type === 'read_aloud' ? 'Прочитайте вслух' : 'Ответьте на вопрос'}</Badge>
            <span className="t-h2">{q.kz}</span>
            {showRu ? (
              <span className="muted">{q.ru}</span>
            ) : (
              <button className="link t-small" onClick={() => setShowRu(true)}>
                Показать перевод
              </button>
            )}
          </div>
          <Wave rec={phase === 'rec'} />
          {audioUrl && <audio src={audioUrl} controls style={{ width: '100%' }} />}
          {micError && <p className="error-text" style={{ textAlign: 'center' }}>{micError}</p>}
          <div className="call-ctrls">
            <button className="round-btn" onClick={() => setShowRu((v) => !v)}>
              <span>
                <Icon name="text" size={22} />
              </span>
              Перевод
            </button>
            {phase === 'rec' ? (
              <button className="round-btn big rec" onClick={stopRec}>
                <span>
                  <Icon name="pause" size={30} />
                </span>
                Стоп
              </button>
            ) : (
              <button className="round-btn big" onClick={startRec} disabled={phase === 'speaking'}>
                <span>
                  <Icon name="mic" size={30} />
                </span>
                {phase === 'recorded' ? 'Перезаписать' : 'Ответить'}
              </button>
            )}
            <button className="round-btn ok" onClick={next} disabled={phase !== 'recorded'}>
              <span>
                <Icon name={i + 1 < scenario.length ? 'arrow' : 'check'} size={22} />
              </span>
              {i + 1 < scenario.length ? 'Дальше' : 'Завершить'}
            </button>
          </div>
        </div>

        <aside className="call-side">
          <div className="ui-card pad-20 col" style={{ gap: 12 }}>
            <h3 className="t-h3">Вопросы звонка</h3>
            {scenario.map((s, k) => (
              <div key={k} className="q-list-item">
                <span className={`q-dot ${k < i ? 'done' : k === i ? 'now' : ''}`}>{k < i ? <Icon name="check" size={12} /> : k + 1}</span>
                <span className={k > i ? 'faint' : ''} style={{ fontWeight: k === i ? 700 : 500 }}>
                  {k <= i ? s.kz : s.type === 'read_aloud' ? 'Прочитать вслух' : 'Вопрос'}
                </span>
              </div>
            ))}
          </div>
          <div className="info-note">
            <Icon name="sparkle" size={18} />
            <span>Говорите спокойно — ошибки нормальны. В конце звонка будет разбор: что сказать правильнее и над какими звуками поработать.</span>
          </div>
          <DemoNote task="задачи 17–20">Запись остаётся в браузере. Распознавание речи и ИИ-разбор подключит бэкенд.</DemoNote>
        </aside>
      </div>
    </Player>
  )
}

export function CallReport() {
  const entry = useLessonEntry()
  const r = DEMO_REPORT
  if (!entry) return <Navigate to="/home" replace />
  const { m } = entry
  return (
    <Player wide entry={entry} stepId="call" title="Разбор звонка" sub={`Урок ${m.number}.1 · ${m.title}`}>
      <div className="report-grid">
        <div className="col">
          <DemoNote task="задачи 17 и 20">Это пример разбора из макета. Настоящий разбор появится, когда сервер начнёт распознавать речь.</DemoNote>
          <div className="score-card">
            <div className="score-ring">
              <b>{r.score}</b>
              <span className="t-small" style={{ opacity: 0.85 }}>из 100</span>
            </div>
            <div className="col" style={{ gap: 6 }}>
              <h2 className="t-h2">{r.title}</h2>
              <span style={{ opacity: 0.85 }}>{r.summary}</span>
              <span className="chip" style={{ alignSelf: 'flex-start', background: 'rgba(255,255,255,.15)', borderColor: 'transparent', color: '#fff' }}>
                <Icon name="star" size={16} className="c-gold" /> +{r.points} баллов
              </span>
            </div>
          </div>
          <div className="ui-card col" style={{ gap: 14 }}>
            <h3 className="t-h3">Навыки</h3>
            {r.skills.map((s) => (
              <div key={s.name} className="skill-row">
                <span>{s.name}</span>
                <Progress value={s.value / 100} />
                <b style={{ width: 40, textAlign: 'right' }}>{s.value}</b>
              </div>
            ))}
          </div>
          <div className="ui-card col" style={{ gap: 16 }}>
            <h3 className="t-h3">Ваши ответы</h3>
            {r.turns.map((t, k) => (
              <div key={k} className="col" style={{ gap: 8 }}>
                <div className="q-list-item">
                  <span className="q-num">{k + 1}</span>
                  <b>{t.q}</b>
                </div>
                <div className={`turn-a ${t.ok ? 'ok' : ''}`}>
                  <span className="t-small muted">Вы сказали</span>
                  <span>«{t.a}»</span>
                  {t.ok ? (
                    <span className="t-small c-green row" style={{ gap: 6 }}>
                      <Icon name="check" size={14} /> Отлично, без ошибок
                    </span>
                  ) : (
                    <div className="turn-fix">
                      <b className="c-amber">Правильнее: {t.fix}</b>
                      <span className="t-small" style={{ color: '#92400e' }}>
                        {t.why}
                      </span>
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
        <div className="col">
          <div className="ui-card col" style={{ gap: 14 }}>
            <h3 className="t-h3">Над чем поработать</h3>
            {r.tips.map(([a, b], k) => (
              <div key={a} className="row" style={{ alignItems: 'flex-start' }}>
                <span className="tip-num">{k + 1}</span>
                <span>
                  <b>{a}</b>
                  <br />
                  <span className="t-small muted">{b}</span>
                </span>
              </div>
            ))}
          </div>
          <div className="ui-card col" style={{ gap: 12 }}>
            <h3 className="t-h3">Казахские звуки</h3>
            <div className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
              {r.sounds.map(([s, ok]) => (
                <span key={s} className={`sound-chip ${ok ? 'ok' : 'bad'}`}>
                  {s} <Icon name={ok ? 'check' : 'x'} size={14} />
                </span>
              ))}
            </div>
          </div>
          <Button size="l" block to="/home" iconRight="arrow">
            Урок завершён · к карте
          </Button>
          <Button kind="secondary" size="l" block icon="repeat" to={`/lessons/${m.id}/call`}>
            Позвонить ещё раз
          </Button>
        </div>
      </div>
    </Player>
  )
}

// /calls — история звонков (Figma «Ученик · Звонки»)
export function CallsPage() {
  const { user } = useAuth()
  const { getModule } = useContent()
  const calls = loadCalls(user.id)
  return (
    <>
      <TopBar title="Звонки" sub="Разговор с персонажем в конце каждого урока" />
      <div className="content">
        <div className="grow">
          <DemoNote task="задача 17">История звонков пока хранится только в этом браузере.</DemoNote>
          {calls.length === 0 ? (
            <div className="ui-card result-card">
              <div className="char-ring">
                <span>{CHARACTER.letter}</span>
              </div>
              <h2 className="t-h2">Звонков пока не было</h2>
              <p className="muted">Звонок открывается после теста — это последний шаг урока.</p>
              <Button size="l" to="/home">
                К урокам
              </Button>
            </div>
          ) : (
            <div className="ui-card pad-0 table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Урок</th>
                    <th className="hide-sm">Дата</th>
                    <th>Оценка</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {calls.map((c, k) => {
                    const mod = getModule(c.moduleId)
                    return (
                      <tr key={k}>
                        <td>
                          <b>
                            {mod ? `${mod.number}.1 · ${mod.title}` : 'Урок'}
                          </b>
                          <div className="t-small muted">{c.answers} ответов</div>
                        </td>
                        <td className="hide-sm muted">{new Date(c.at).toLocaleString('ru', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}</td>
                        <td>
                          <Badge tone="green">{c.score} / 100</Badge>
                        </td>
                        <td style={{ textAlign: 'right' }}>
                          <Link to={`/lessons/${c.moduleId}/call/report`} className="link">
                            Разбор
                          </Link>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
        <aside className="aside">
          <div className="ui-card pad-20 col" style={{ gap: 12, alignItems: 'center', textAlign: 'center' }}>
            <div className="char-ring">
              <span>{CHARACTER.letter}</span>
            </div>
            <b className="t-h3">{CHARACTER.name}</b>
            <span className="t-small muted">{CHARACTER.note}</span>
          </div>
        </aside>
      </div>
    </>
  )
}
