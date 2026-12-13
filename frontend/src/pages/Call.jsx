import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { api, errorText } from '../api/client.js'
import Icon from '../components/Icon.jsx'
import { TopBar } from '../components/StudentLayout.jsx'
import { Badge, Button, DemoNote, Progress, Spinner } from '../components/ui.jsx'
import { useAuth } from '../store/auth.jsx'
import { CHARACTER, DEMO_REPORT, scenarioFor } from '../store/demo.js'
import { callState, loadCalls, saveCall, saveCallScore } from '../store/path.js'
import { LessonError, Player, useLessonFromRoute } from './Lesson.jsx'
import { SpeakingProgress } from './Progress.jsx'

// Figma «Ученик · Звонок с персонажем», «Разбор звонка», «Звонки».
//
// Если у урока есть опубликованный сценарий на сервере (backend/speaking), звонок настоящий:
// согласие на запись голоса → POST /api/calls/ → каждый ответ уходит на сервер (202, проверяет ИИ-сервис
// через очередь) → finish → разбор GET /api/calls/{id}/report/ (202, пока ИИ проверяет).
// Сценария нет — учебный демо-звонок: запись остаётся в браузере, разбор — пример из макета.

const BARS = 28
const MAX_SECONDS = 60
const REPORT_POLL_MS = 3000
const REPORT_POLL_LIMIT = 60 // ~3 мин, дальше — «разбор появится позже»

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

// Персонаж: с сервера (characters) или из демо
const characterOf = (scenario) => {
  const c = scenario?.character
  if (!c) return CHARACTER
  return { name: c.name, letter: c.name.slice(0, 1).toUpperCase(), note: c.description || 'собеседник', avatar: c.avatar_url }
}

function Avatar({ character, speaking }) {
  return (
    <div className={`char-ring ${speaking ? 'speaking' : ''}`}>
      {character.avatar ? <img src={character.avatar} alt="" className="char-img" /> : <span>{character.letter}</span>}
    </div>
  )
}

// Демо-сценарий строится по уроку (store/demo.js): номер модуля, название, слова
const demoSteps = (lesson) =>
  scenarioFor({
    number: lesson.module.number,
    title: lesson.title,
    titleRu: lesson.titleRu || lesson.module.titleRu,
    words: lesson.words,
  }).map((s, k) => ({ id: `demo-${k}`, type: s.type, kz: s.kz, ru: s.ru, maxSeconds: MAX_SECONDS }))

const serverSteps = (scenario) =>
  scenario.steps.map((s) => ({
    id: s.id,
    type: s.type,
    kz: s.text_kz,
    ru: s.text_ru,
    maxSeconds: Math.min(s.max_seconds, MAX_SECONDS),
    audio: s.audio_url, // голос персонажа: синтез при сохранении сценария или запись учителя; null — только текст
  }))

const SPEAK_MS = 1600 // реплика без голоса: персонаж «говорит» столько, потом можно отвечать
const SLOW_RATE = 0.75

/** Голос персонажа: один <audio> на звонок. play() → onEnd; браузер запретил автозапуск → onBlocked. */
function useVoice() {
  const ref = useRef(null)
  const [playing, setPlaying] = useState(false)
  const [slow, setSlow] = useState(false)
  if (!ref.current && typeof Audio !== 'undefined') ref.current = new Audio()

  const stop = useCallback(() => {
    const a = ref.current
    if (!a) return
    a.onended = a.onerror = null
    a.pause()
    setPlaying(false)
  }, [])

  const play = useCallback(
    (src, { onEnd, onBlocked } = {}) => {
      const a = ref.current
      if (!a || !src) return onBlocked?.()
      stop()
      if (a.src !== new URL(src, location.href).href) a.src = src
      a.currentTime = 0
      a.playbackRate = slow ? SLOW_RATE : 1
      const done = () => {
        a.onended = a.onerror = null
        setPlaying(false)
        onEnd?.()
      }
      a.onended = done
      a.onerror = () => {
        a.onended = a.onerror = null
        setPlaying(false)
        onBlocked?.()
      }
      setPlaying(true)
      a.play().catch(() => {
        // автозапуск запрещён (нет жеста пользователя) или файл не загрузился — покажем кнопку
        a.onended = a.onerror = null
        setPlaying(false)
        onBlocked?.()
      })
    },
    [slow, stop],
  )

  useEffect(() => () => ref.current?.pause(), [])
  useEffect(() => {
    if (ref.current) ref.current.playbackRate = slow ? SLOW_RATE : 1
  }, [slow])
  return { play, stop, playing, slow, setSlow }
}

/** Сценарий урока: { mode: 'loading' | 'server' | 'demo' | 'error', scenario, error, reload } */
function useCallScenario(lessonId) {
  const [state, setState] = useState({ mode: 'loading' })
  const load = useCallback(() => {
    if (!lessonId) return
    setState({ mode: 'loading' })
    api
      .callScenario(lessonId)
      .then((scenario) => setState({ mode: 'server', scenario }))
      .catch((error) => setState(error.status === 404 ? { mode: 'demo' } : { mode: 'error', error }))
  }, [lessonId])
  useEffect(load, [load])
  return { ...state, reload: load }
}

// ---------------------------------------------------------------- согласие

function ConsentScreen({ lesson, character, onAccept, busy, error }) {
  return (
    <Player lesson={lesson} stepId="call" title={`Звонок · ${character.name}`} sub="Перед первым звонком">
      <div className="ui-card result-card consent-card">
        <Avatar character={character} />
        <h1 className="t-h1">Можно записывать ваш голос?</h1>
        <div className="col consent-text">
          <p>В звонке вы отвечаете голосом. Чтобы сделать разбор, мы:</p>
          <ul>
            <li>сохраняем запись каждого ответа на сервере Tildes;</li>
            <li>распознаём речь нашей моделью и сравниваем с заданием — сами записи не уходят сторонним сервисам;</li>
            <li>
              текст ответа на вопрос (без записи голоса и без имени) отправляем языковой модели — она проверяет грамматику и
              подсказывает, как сказать правильнее;
            </li>
            <li>удаляем записи через 90 дней. Текст ответа и оценка остаются в вашем разборе.</li>
          </ul>
          <p className="t-small muted">
            Согласие можно отозвать в любой момент — тогда все ваши записи удалятся сразу. Без согласия звонок недоступен, остальные шаги урока — да.
          </p>
        </div>
        {error && <p className="error-text">{error}</p>}
        <div className="row" style={{ justifyContent: 'center', flexWrap: 'wrap' }}>
          <Button size="l" icon="mic" onClick={onAccept} disabled={busy}>
            {busy ? 'Сохраняем…' : 'Согласен, начать звонок'}
          </Button>
          <Button kind="secondary" size="l" to={`/lessons/${lesson.id}`}>
            Не сейчас
          </Button>
        </div>
      </div>
    </Player>
  )
}

// ---------------------------------------------------------------- звонок

const UPLOAD_LABEL = { sending: 'отправляется…', sent: 'отправлен', error: 'не отправлен', skipped: 'пропущен', kept: 'записан' }

// Формат записи: webm/opus (Chrome, Firefox, Edge); ogg/opus — запасной; Safari умеет только mp4/aac.
// ИИ-сервис декодирует любой из них через ffmpeg.
const MIME_TYPES = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/webm', 'audio/mp4']
const AUDIO_BITRATE = 32000 // речь: 32 кбит/с хватает, 60 с ≈ 240 КБ
const pickMimeType = () => (typeof MediaRecorder === 'undefined' ? null : MIME_TYPES.find((t) => MediaRecorder.isTypeSupported?.(t)) || '')

// Почему не получилось записать — понятным языком и что делать
function micProblem(err) {
  const name = err?.name || err
  if (name === 'unsupported')
    return {
      kind: 'unsupported',
      title: 'Браузер не умеет записывать звук',
      text: window.isSecureContext
        ? 'Откройте звонок в свежей версии Chrome, Edge, Firefox или Safari.'
        : 'Запись работает только по защищённому адресу (https). Откройте сайт по https или с localhost.',
      retry: false,
    }
  if (name === 'NotAllowedError' || name === 'SecurityError' || name === 'denied')
    return {
      kind: 'denied',
      title: 'Нет доступа к микрофону',
      text: 'Вы запретили сайту микрофон. Нажмите на значок замка слева от адреса сайта → «Микрофон» → «Разрешить», затем «Попробовать снова».',
      retry: true,
    }
  if (name === 'NotFoundError' || name === 'OverconstrainedError')
    return { kind: 'missing', title: 'Микрофон не найден', text: 'Подключите микрофон или гарнитуру и попробуйте снова.', retry: true }
  if (name === 'NotReadableError' || name === 'AbortError')
    return {
      kind: 'busy',
      title: 'Микрофон занят',
      text: 'Его использует другая программа (Zoom, Teams, запись экрана). Закройте её и попробуйте снова.',
      retry: true,
    }
  if (name === 'empty')
    return { kind: 'empty', title: 'Запись получилась пустой', text: 'Проверьте, что выбран нужный микрофон, и запишите ответ ещё раз.', retry: true }
  return { kind: 'other', title: 'Не удалось начать запись', text: 'Попробуйте ещё раз или перезагрузите страницу.', retry: true }
}

function MicAlert({ problem, onRetry, onSkip, server }) {
  return (
    <div className="mic-alert" role="alert">
      <Icon name="mic" size={20} />
      <div className="col" style={{ gap: 4, flex: 1 }}>
        <b>{problem.title}</b>
        <span className="t-small">{problem.text}</span>
        <span className="t-small muted">
          {server ? 'Можно пропустить вопрос — в разборе он будет без ответа.' : 'Можно пропустить вопрос и продолжить звонок.'}
        </span>
        <div className="row" style={{ gap: 12, marginTop: 4, flexWrap: 'wrap' }}>
          {problem.retry && (
            <Button size="m" icon="repeat" onClick={onRetry}>
              Попробовать снова
            </Button>
          )}
          <button className="link t-small" onClick={onSkip}>
            Пропустить вопрос
          </button>
        </div>
      </div>
    </div>
  )
}

// Таймер записи: сколько прошло из лимита шага (≤ 60 с); последние 10 с — красным
function RecTimer({ seconds, max }) {
  const left = Math.max(0, max - seconds)
  return (
    <div className={`rec-timer ${left <= 10 ? 'ending' : ''}`} role="timer" aria-label={`Запись: ${seconds} из ${max} секунд`}>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <b>
          <span className="live-dot" /> {fmt(Math.min(seconds, max))}
        </b>
        <span className="t-small muted">{left > 0 ? `осталось ${left} с` : 'время вышло'}</span>
      </div>
      <div className="rec-timer-bar">
        <i style={{ width: `${Math.min(100, (seconds / max) * 100)}%` }} />
      </div>
    </div>
  )
}

export function CallPage() {
  const { data: lesson, error, reload } = useLessonFromRoute()
  const { user } = useAuth()
  const navigate = useNavigate()
  const sc = useCallScenario(lesson?.id)
  const server = sc.mode === 'server'

  // серверный звонок: согласие → сессия
  const [consent, setConsent] = useState(null) // null — грузим, true / false
  const [consentBusy, setConsentBusy] = useState(false)
  const [consentError, setConsentError] = useState('')
  const [callId, setCallId] = useState(null)
  const [callError, setCallError] = useState(null)

  const [i, setI] = useState(0)
  const [phase, setPhase] = useState('speaking') // speaking | ready | rec | recorded
  const [answered, setAnswered] = useState(0)
  const [seconds, setSeconds] = useState(0)
  const [recSeconds, setRecSeconds] = useState(0)
  const [showRu, setShowRu] = useState(false)
  const [mic, setMic] = useState(null) // micProblem(...) | null
  const [audioUrl, setAudioUrl] = useState(null)
  const [uploads, setUploads] = useState({}) // stepId → sending | sent | error | skipped | kept
  const [finishing, setFinishing] = useState(false)
  const [finishError, setFinishError] = useState('')
  const [voiceBlocked, setVoiceBlocked] = useState(false) // автозапуск голоса запрещён — нужна кнопка
  const voice = useVoice()

  const recRef = useRef(null)
  const chunks = useRef([])
  const blobRef = useRef(null) // { blob, duration } последней записи
  const recStart = useRef(0)
  const pending = useRef({}) // stepId → { promise, blob, duration }

  const steps = server ? serverSteps(sc.scenario) : lesson && sc.mode === 'demo' ? demoSteps(lesson) : []
  const character = characterOf(sc.scenario)
  const q = steps[i]

  // согласие (только для серверного звонка)
  useEffect(() => {
    if (!server) return
    api
      .voiceConsent()
      .then((c) => setConsent(c.accepted))
      .catch(() => setConsent(false))
  }, [server])

  // сессия звонка — после согласия
  useEffect(() => {
    if (!server || consent !== true || callId) return
    api
      .startCall(lesson.id)
      .then((call) => setCallId(call.id))
      .catch((e) => (e.data?.code === 'consent_required' ? setConsent(false) : setCallError(e)))
  }, [server, consent, callId, lesson?.id])

  const ready = sc.mode === 'demo' || (server && callId)

  // Заранее: браузер без записи или микрофон уже запрещён — предупреждаем до первой попытки
  useEffect(() => {
    if (!ready) return
    if (!navigator.mediaDevices?.getUserMedia || pickMimeType() === null) {
      setMic(micProblem('unsupported'))
      return
    }
    let status
    const update = () => setMic((m) => (status.state === 'denied' ? micProblem('denied') : m?.kind === 'denied' ? null : m))
    navigator.permissions
      ?.query({ name: 'microphone' })
      .then((s) => {
        status = s
        update()
        s.onchange = update // разрешили в настройках сайта — плашка уходит сама
      })
      .catch(() => {}) // Firefox/Safari могут не знать 'microphone' — узнаем при первой записи
    return () => status && (status.onchange = null)
  }, [ready])

  // таймер звонка
  useEffect(() => {
    if (!ready) return
    const t = setInterval(() => setSeconds((s) => s + 1), 1000)
    return () => clearInterval(t)
  }, [ready])

  // персонаж говорит: есть голос — проигрываем, отвечать можно после реплики; нет — ~1,6 с анимации
  const src = q?.audio
  useEffect(() => {
    if (!ready) return
    setPhase('speaking')
    setAudioUrl(null)
    setVoiceBlocked(false)
    blobRef.current = null
    if (!src) {
      const t = setTimeout(() => setPhase('ready'), SPEAK_MS)
      return () => clearTimeout(t)
    }
    const toReady = () => setPhase((p) => (p === 'speaking' ? 'ready' : p))
    voice.play(src, {
      onEnd: toReady,
      onBlocked: () => {
        setVoiceBlocked(true)
        toReady()
      },
    })
    return () => voice.stop()
    // голос перезапускается только при смене шага (voice.play меняется вместе с «медленнее»)
  }, [i, ready, src])

  // запись: счётчик и автостоп на пределе шага (сервер не примет запись длиннее)
  useEffect(() => {
    if (phase !== 'rec') return
    const t = setInterval(() => {
      const s = Math.floor((performance.now() - recStart.current) / 1000)
      setRecSeconds(s)
      if (q && s >= q.maxSeconds && recRef.current?.state === 'recording') recRef.current.stop()
    }, 250)
    return () => clearInterval(t)
  }, [phase, q])

  useEffect(() => () => recRef.current?.stream?.getTracks().forEach((t) => t.stop()), [])

  if (error) return <LessonError error={error} onRetry={reload} />
  if (!lesson || sc.mode === 'loading') return <Spinner />
  // Звонок открывается после всех шагов урока
  if (callState(lesson, loadCalls(user.id)) === 'locked') return <Navigate to={`/lessons/${lesson.id}`} replace />
  if (sc.mode === 'error' || callError) return <LessonError error={sc.error || callError} onRetry={sc.error ? sc.reload : () => setCallError(null)} />

  if (server && consent === null) return <Spinner />
  if (server && consent === false) {
    const accept = () => {
      setConsentBusy(true)
      setConsentError('')
      api
        .acceptVoiceConsent()
        .then(() => setConsent(true))
        .catch((e) => setConsentError(errorText(e)))
        .finally(() => setConsentBusy(false))
    }
    return <ConsentScreen lesson={lesson} character={character} onAccept={accept} busy={consentBusy} error={consentError} />
  }
  if (!ready) return <Spinner />

  const replay = () => {
    setVoiceBlocked(false)
    voice.play(q.audio, { onBlocked: () => setVoiceBlocked(true) })
  }

  const startRec = async () => {
    voice.stop() // иначе голос персонажа попадёт в запись
    if (phase === 'speaking') setPhase('ready')
    const mimeType = pickMimeType()
    if (!navigator.mediaDevices?.getUserMedia || mimeType === null) return setMic(micProblem('unsupported'))
    let stream
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 } })
    } catch (e) {
      setMic(micProblem(e))
      return
    }
    try {
      const rec = new MediaRecorder(stream, mimeType ? { mimeType, audioBitsPerSecond: AUDIO_BITRATE } : undefined)
      chunks.current = []
      rec.ondataavailable = (e) => e.data.size && chunks.current.push(e.data)
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop())
        const blob = new Blob(chunks.current, { type: rec.mimeType || mimeType || 'audio/webm' })
        if (!blob.size) {
          setMic(micProblem('empty'))
          setPhase('ready')
          return
        }
        const duration = Math.min((performance.now() - recStart.current) / 1000, q.maxSeconds)
        blobRef.current = { blob, duration: Math.max(duration, 0.1) }
        setAudioUrl((old) => {
          if (old) URL.revokeObjectURL(old)
          return URL.createObjectURL(blob)
        })
        setPhase('recorded')
      }
      setMic(null)
      recStart.current = performance.now()
      setRecSeconds(0)
      rec.start() // одним куском: так в webm попадает длительность и плеер показывает «0:03»
      recRef.current = rec
      setPhase('rec')
    } catch (e) {
      stream.getTracks().forEach((t) => t.stop())
      setMic(micProblem(e))
    }
  }
  const stopRec = () => recRef.current?.state === 'recording' && recRef.current.stop()

  // Загрузка ответа сразу после шага: ученик идёт дальше, статус — в «Ходе звонка»
  const send = (stepId, rec) => {
    setUploads((u) => ({ ...u, [stepId]: 'sending' }))
    const promise = api
      .uploadCallAnswer(callId, stepId, rec.blob, rec.duration)
      .then(() => setUploads((u) => ({ ...u, [stepId]: 'sent' })))
      .catch((e) => {
        setUploads((u) => ({ ...u, [stepId]: 'error' }))
        throw e
      })
    promise.catch(() => {}) // ошибку покажет «Ход звонка», а finish() её дождётся
    pending.current[stepId] = { ...rec, promise }
    return promise
  }

  const finish = async () => {
    setFinishing(true)
    setFinishError('')
    const results = await Promise.allSettled(Object.values(pending.current).map((p) => p.promise))
    if (results.some((r) => r.status === 'rejected')) {
      setFinishing(false)
      setFinishError('Часть ответов не отправилась. Нажмите «Повторить» в «Ходе звонка» или завершите без них.')
      return
    }
    try {
      await api.finishCall(callId)
      saveCall(user.id, lesson, answered, { callId })
      navigate(`/lessons/${lesson.id}/call/report?call=${callId}`, { replace: true })
    } catch (e) {
      setFinishing(false)
      setFinishError(errorText(e))
    }
  }

  // «Отправить» (есть запись) или «Пропустить вопрос» (нет записи): шаг закрыт, переходим к следующему
  const next = ({ skip = false } = {}) => {
    const recorded = !skip && !!blobRef.current
    if (recorded) server ? send(q.id, blobRef.current) : setUploads((u) => ({ ...u, [q.id]: 'kept' }))
    else setUploads((u) => ({ ...u, [q.id]: 'skipped' }))
    const count = answered + (recorded ? 1 : 0)
    setAnswered(count)
    setShowRu(false)
    if (mic?.kind !== 'denied' && mic?.kind !== 'unsupported') setMic(null)
    if (i + 1 < steps.length) setI(i + 1)
    else if (server) finish()
    else {
      saveCall(user.id, lesson, count)
      navigate(`/lessons/${lesson.id}/call/report`, { replace: true })
    }
  }

  const failed = Object.entries(uploads).filter(([, st]) => st === 'error')
  const retry = (stepId) => {
    const p = pending.current[stepId]
    if (p) send(stepId, p)
  }
  const finishWithout = () => {
    failed.forEach(([id]) => delete pending.current[id])
    finish()
  }
  const last = i + 1 >= steps.length
  const sendLabel = server ? (last ? 'Отправить и завершить' : 'Отправить') : last ? 'Завершить' : 'Дальше'
  const statusLine =
    phase === 'speaking' || voice.playing ? 'говорит…' : phase === 'rec' ? 'слушает вас…' : phase === 'recorded' ? 'ответ записан — прослушайте и отправьте' : character.note

  return (
    <Player
      lesson={lesson}
      stepId="call"
      wide
      title={`Звонок · ${character.name}`}
      sub={`Вопрос ${i + 1} из ${steps.length}`}
      right={
        <span className="chip hide-mobile">
          <span className="live-dot" /> {fmt(seconds)}
        </span>
      }
    >
      <div className="call-wrap">
        <div className="call-card">
          <Avatar character={character} speaking={phase === 'speaking' || voice.playing} />
          <div style={{ textAlign: 'center' }}>
            <b className="t-h3">{character.name}</b>
            <div className="t-small muted">{statusLine}</div>
          </div>
          <div className="call-q">
            <Badge tone={q.type === 'read_aloud' ? 'blue' : 'violet'}>{q.type === 'read_aloud' ? 'Прочитайте вслух' : 'Ответьте на вопрос'}</Badge>
            <span className="t-h2">{q.kz}</span>
            {q.audio && (
              <div className="voice-ctrls">
                <button
                  className={`voice-btn ${voiceBlocked ? 'attention' : ''}`}
                  onClick={voice.playing ? voice.stop : replay}
                  disabled={phase === 'rec'}
                  aria-label={voice.playing ? 'Остановить реплику' : 'Прослушать реплику'}
                >
                  <Icon name={voice.playing ? 'pause' : 'volume'} size={16} />
                  {voice.playing ? 'Стоп' : voiceBlocked ? 'Нажмите, чтобы услышать вопрос' : 'Прослушать ещё раз'}
                </button>
                <button
                  className={`voice-btn ${voice.slow ? 'on' : ''}`}
                  onClick={() => voice.setSlow((v) => !v)}
                  aria-pressed={voice.slow}
                  title="Воспроизводить медленнее"
                >
                  Медленнее
                </button>
              </div>
            )}
            {q.ru &&
              (showRu ? (
                <span className="muted">{q.ru}</span>
              ) : (
                <button className="link t-small" onClick={() => setShowRu(true)}>
                  Показать перевод
                </button>
              ))}
          </div>
          <Wave rec={phase === 'rec'} />
          {phase === 'rec' && <RecTimer seconds={recSeconds} max={q.maxSeconds} />}
          {phase === 'recorded' && audioUrl && <audio src={audioUrl} controls style={{ width: '100%' }} aria-label="Ваш ответ" />}
          {mic && phase !== 'rec' && <MicAlert problem={mic} server={server} onRetry={startRec} onSkip={() => next({ skip: true })} />}
          {finishing && (
            <p className="muted row" style={{ justifyContent: 'center', gap: 8 }}>
              <span className="spinner sm" /> Отправляем ответы…
            </p>
          )}
          {finishError && (
            <div className="col" style={{ alignItems: 'center', gap: 8 }}>
              <p className="error-text" style={{ textAlign: 'center' }}>{finishError}</p>
              {failed.length > 0 && (
                <button className="link t-small" onClick={finishWithout}>
                  Завершить без неотправленных ответов
                </button>
              )}
            </div>
          )}
          <div className="call-ctrls">
            <button className="round-btn" onClick={() => setShowRu((v) => !v)} disabled={!q.ru}>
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
              <button
                className="round-btn big"
                onClick={startRec}
                disabled={(phase === 'speaking' && !q.audio) || finishing || mic?.kind === 'unsupported'}
              >
                <span>
                  <Icon name={phase === 'recorded' ? 'repeat' : 'mic'} size={30} />
                </span>
                {phase === 'recorded' ? 'Перезаписать' : 'Ответить'}
              </button>
            )}
            <button className="round-btn ok" onClick={() => next()} disabled={phase !== 'recorded' || finishing}>
              <span>
                <Icon name={last ? 'check' : 'arrow'} size={22} />
              </span>
              {sendLabel}
            </button>
          </div>
          {!mic && (phase === 'ready' || phase === 'recorded') && !finishing && (
            <button className="link t-small muted" onClick={() => next({ skip: true })}>
              Пропустить вопрос
            </button>
          )}
        </div>

        <aside className="call-side">
          <div className="ui-card pad-20 col" style={{ gap: 12 }}>
            <h3 className="t-h3">Ход звонка</h3>
            {steps.map((s, k) => {
              const st = uploads[s.id]
              return (
                <div key={s.id} className="q-list-item">
                  <span className={`q-dot ${k < i ? (st === 'skipped' ? 'skip' : 'done') : k === i ? 'now' : ''}`}>
                    {k < i ? <Icon name={st === 'skipped' ? 'x' : 'check'} size={12} /> : k + 1}
                  </span>
                  <span className={k > i ? 'faint' : ''} style={{ fontWeight: k === i ? 700 : 500, flex: 1 }}>
                    {k <= i ? s.kz : s.type === 'read_aloud' ? 'Прочитать вслух' : 'Вопрос'}
                    {st && (
                      <span className={`t-small upload-state ${st}`}>
                        {' · '}
                        {UPLOAD_LABEL[st]}
                        {st === 'error' && (
                          <button className="link t-small" onClick={() => retry(s.id)}>
                            {' '}
                            Повторить
                          </button>
                        )}
                      </span>
                    )}
                  </span>
                </div>
              )
            })}
            <Progress value={i / steps.length} />
            <span className="t-small muted">
              Отвечено {answered} из {steps.length}
            </span>
          </div>
          <div className="info-note">
            <Icon name="sparkle" size={18} />
            <span>
              Говорите спокойно — ошибки нормальны. На ответ — до {q.maxSeconds} секунд: запись остановится сама. Перед отправкой ответ можно
              прослушать и перезаписать.
            </span>
          </div>
          {!server && (
            <DemoNote>У этого урока ещё нет сценария звонка — это учебный звонок: запись остаётся в браузере, разбор — пример.</DemoNote>
          )}
        </aside>
      </div>
    </Player>
  )
}

// ---------------------------------------------------------------- разбор

const reportTitle = (score) =>
  score >= 85 ? 'Өте жақсы! Отлично получилось' : score >= 60 ? 'Тамаша! Хорошо, есть над чем поработать' : 'Жақсы бастама! Стоит потренироваться ещё'

/** Разбор с сервера: опрашиваем раз в REPORT_POLL_MS, пока ИИ проверяет ответы (202).
 *  Ошибка сети — опрос останавливается, retry() запускает заново; уже полученный разбор остаётся на экране. */
function useCallReport(callId) {
  const [state, setState] = useState({ report: null, error: null, timedOut: false })
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    if (!callId) return
    let stop = false
    let timer
    let tries = 0
    const poll = () =>
      api
        .callReport(callId)
        .then(({ status, data }) => {
          if (stop) return
          const waiting = status === 202
          tries += 1
          const timedOut = waiting && tries >= REPORT_POLL_LIMIT
          setState({ report: data, error: null, timedOut })
          if (waiting && !timedOut) timer = setTimeout(poll, REPORT_POLL_MS)
        })
        .catch((error) => !stop && setState((s) => ({ ...s, error })))
    setState((s) => ({ ...s, error: null, timedOut: false }))
    poll()
    return () => {
      stop = true
      clearTimeout(timer)
    }
  }, [callId, attempt])
  const retry = useCallback(() => setAttempt((n) => n + 1), [])
  return { ...state, retry }
}

/** id звонка для разбора: из ?call=… или последний звонок этого урока на сервере */
function useReportCallId(lessonId) {
  const [params] = useSearchParams()
  const fromUrl = params.get('call')
  const [found, setFound] = useState(fromUrl ? { id: fromUrl } : null)
  useEffect(() => {
    if (fromUrl || !lessonId) return
    api
      .calls()
      .then((list) => setFound({ id: list.find((c) => c.lesson_id === lessonId && c.status === 'finished')?.id || null }))
      .catch(() => setFound({ id: null }))
  }, [fromUrl, lessonId])
  return found // null — ищем, { id: null } — серверного звонка нет
}

export function CallReport() {
  const { data: lesson, error, reload } = useLessonFromRoute()
  const found = useReportCallId(lesson?.id)
  if (error) return <LessonError error={error} onRetry={reload} />
  if (!lesson || !found) return <Spinner />
  return found.id ? <ServerReport lesson={lesson} callId={found.id} /> : <DemoReport lesson={lesson} />
}

const KZ_LETTERS = ['ә', 'ғ', 'қ', 'ң', 'ө', 'ұ', 'ү', 'һ', 'і']
const isFailed = (t) => t.status === 'failed' || t.status === 'error' // error — старое имя статуса

/** Текст ошибки загрузки разбора — для ученика, без технических подробностей */
function reportErrorText(err) {
  if (err?.status === 404) return 'Такого звонка нет — возможно, он удалён или сделан из другого аккаунта.'
  if (!err?.status) return 'Нет связи с сервером. Проверьте интернет и попробуйте снова.'
  if (err.status >= 500) return `Сервер не отвечает (ошибка ${err.status}). Попробуйте через минуту.`
  return errorText(err)
}

/** Одна фраза под оценкой: сколько ответили и где больше всего ошибок */
function reportSummary(r) {
  const answered = `Вы ответили на ${r.answered} ${plural(r.answered, 'вопрос', 'вопроса', 'вопросов')} из ${r.total}.`
  const worst = Object.entries(r.sounds || {})
    .map(([letter, s]) => [letter, s.total - s.ok])
    .filter(([, miss]) => miss > 0)
    .sort((a, b) => b[1] - a[1])[0]
  if (worst) return `${answered} Больше всего ошибок — в звуке «${worst[0]}».`
  const fix = (r.tips || []).find((h) => h.kind === 'fix')
  if (fix) return `${answered} Главное, над чем поработать: ${fix.title.toLowerCase()}.`
  return `${answered} Ошибок не нашли — так держать!`
}

function ServerReport({ lesson, callId }) {
  const { user } = useAuth()
  const { report, error, timedOut, retry } = useCallReport(callId)
  const ready = report?.status === 'ready'

  useEffect(() => {
    if (ready) saveCallScore(user.id, callId, report.score)
  }, [ready, report, user.id, callId])

  const head = { lesson, stepId: 'call', title: 'Разбор звонка', sub: `Урок ${lesson.code} · ${lesson.title}` }
  if (!report && error)
    return (
      <Player {...head}>
        <ReportProblem
          title="Не удалось загрузить разбор"
          text={reportErrorText(error)}
          onRetry={error.status === 404 ? null : retry}
          action={
            <Button kind="secondary" size="m" to="/home">
              К карте уроков
            </Button>
          }
        />
      </Player>
    )
  if (!report) return <Spinner />

  const answered = report.turns.filter((t) => t.status !== 'missed')
  const checked = answered.filter((t) => t.status !== 'pending').length // пропущенные шаги проверять нечего
  const allFailed = ready && answered.length > 0 && answered.every(isFailed)
  const character = report.character
  return (
    <Player wide {...head}>
      <div className="report-grid">
        <div className="col">
          {error && (
            <div className="report-alert">
              <Icon name="x" size={16} />
              <span className="t-small" style={{ flex: 1 }}>
                Разбор не обновляется: {reportErrorText(error)}
              </span>
              <Button kind="secondary" size="m" icon="repeat" onClick={retry}>
                Повторить
              </Button>
            </div>
          )}
          {!ready ? (
            <div className="ui-card col report-wait" style={{ gap: 12 }}>
              <div className="row" style={{ gap: 10 }}>
                {!timedOut && !error && <span className="spinner sm" />}
                <h2 className="t-h3">{timedOut ? 'Разбор ещё готовится' : 'Готовим разбор…'}</h2>
              </div>
              <Progress value={answered.length ? checked / answered.length : 0} />
              <span className="t-small muted">
                {timedOut
                  ? 'Проверка речи занимает дольше обычного. Разбор появится в разделе «Звонки» — можно вернуться к нему позже.'
                  : `Слушаем ваши ответы: проверено ${checked} из ${answered.length}. Обычно это несколько секунд.`}
              </span>
              {timedOut && (
                <Button kind="secondary" size="m" icon="repeat" onClick={retry} style={{ alignSelf: 'flex-start' }}>
                  Проверить ещё раз
                </Button>
              )}
            </div>
          ) : allFailed ? (
            <ReportProblem
              title="Не удалось проверить ответы"
              text={answered.find(isFailed).error || 'Ответы не удалось проверить.'}
              note="Оценки нет — запишите ответы ещё раз."
              action={
                <Button size="m" icon="repeat" to={`/lessons/${lesson.id}/call`}>
                  Позвонить ещё раз
                </Button>
              }
            />
          ) : (
            <div className="score-card">
              <div className="score-ring">
                <b>{report.score}</b>
                <span className="t-small" style={{ opacity: 0.85 }}>
                  из 100
                </span>
              </div>
              <div className="col" style={{ gap: 6 }}>
                <h2 className="t-h2">{reportTitle(report.score)}</h2>
                <span style={{ opacity: 0.85 }}>{reportSummary(report)}</span>
              </div>
            </div>
          )}

          {ready && !allFailed && report.skills?.length > 0 && (
            <div className="ui-card col" style={{ gap: 14 }}>
              <h3 className="t-h3">Навыки</h3>
              {report.skills.map((s) => (
                <div key={s.key} className="skill-row">
                  <span>{s.name}</span>
                  <Progress value={s.value / 100} />
                  <b style={{ width: 40, textAlign: 'right' }}>{s.value}</b>
                </div>
              ))}
            </div>
          )}

          <div className="ui-card col" style={{ gap: 18 }}>
            <h3 className="t-h3">Диалог</h3>
            {report.turns.map((t, k) => (
              <Turn key={t.step_id ?? k} turn={t} character={character} />
            ))}
          </div>
        </div>

        <div className="col">
          {ready && report.tips?.length > 0 && (
            <div className="ui-card col" style={{ gap: 14 }}>
              <h3 className="t-h3">{report.tips.some((h) => h.kind === 'fix') ? 'Над чем поработать' : 'Что получилось'}</h3>
              {report.tips.map((h, k) => (
                <div key={h.code} className="row" style={{ alignItems: 'flex-start' }}>
                  <span className={`tip-num ${h.kind}`}>{h.kind === 'good' ? <Icon name="check" size={14} /> : k + 1}</span>
                  <span>
                    <b>{h.title}</b>
                    {h.count > 1 && <span className="t-small muted"> · в {h.count} {plural(h.count, 'ответе', 'ответах', 'ответах')}</span>}
                    <br />
                    <span className="t-small muted">{h.text}</span>
                  </span>
                </div>
              ))}
            </div>
          )}
          {ready && !allFailed && (
            <div className="ui-card col" style={{ gap: 12 }}>
              <h3 className="t-h3">Казахские звуки</h3>
              <div className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
                {KZ_LETTERS.map((letter) => {
                  const s = report.sounds?.[letter]
                  const state = !s ? 'none' : s.ok === s.total ? 'ok' : 'bad'
                  return (
                    <span
                      key={letter}
                      className={`sound-chip ${state}`}
                      title={
                        s
                          ? `верно ${s.ok} из ${s.total}${s.score != null ? ` · в среднем ${s.score} из 100` : ''}`
                          : 'в этом звонке не встречался'
                      }
                    >
                      {letter}
                      {state !== 'none' && <Icon name={state === 'ok' ? 'check' : 'x'} size={14} />}
                      {s && s.total > 1 && <span className="sound-count">{s.ok}/{s.total}</span>}
                    </span>
                  )
                })}
              </div>
              <span className="t-small muted">По фразам, которые вы читали вслух. Серым — звука в них не было.</span>
            </div>
          )}
          {ready && report.pace?.wpm && (
            <div className="ui-card col" style={{ gap: 10 }}>
              <h3 className="t-h3">Темп речи</h3>
              <div className="pace-stats">
                <div>
                  <b>{report.pace.wpm}</b>
                  <span className="t-small muted">слов в минуту</span>
                </div>
                <div>
                  <b>{report.pace.pauses}</b>
                  <span className="t-small muted">{plural(report.pace.pauses, 'пауза', 'паузы', 'пауз')} от 0,5 с</span>
                </div>
                <div>
                  <b>{fmtSec(report.pace.longest_pause_s)}</b>
                  <span className="t-small muted">самая длинная</span>
                </div>
              </div>
            </div>
          )}
          <Button size="l" block to="/home" iconRight="arrow">
            Урок завершён · к карте
          </Button>
          <Button kind="secondary" size="l" block icon="repeat" to={`/lessons/${lesson.id}/call`}>
            Позвонить ещё раз
          </Button>
        </div>
      </div>
    </Player>
  )
}

/** Состояние «ошибка»: разбор не загрузился или ни один ответ не проверен */
function ReportProblem({ title, text, note, onRetry, action }) {
  return (
    <div className="ui-card col report-problem" style={{ gap: 10 }}>
      <div className="row" style={{ gap: 10 }}>
        <span className="report-problem-icon">
          <Icon name="x" size={18} />
        </span>
        <h2 className="t-h3">{title}</h2>
      </div>
      <span>{text}</span>
      {note && <span className="t-small muted">{note}</span>}
      <div className="row" style={{ gap: 8 }}>
        {onRetry && (
          <Button size="m" icon="repeat" onClick={onRetry}>
            Попробовать снова
          </Button>
        )}
        {action}
      </div>
    </div>
  )
}

/** Что сказал ученик: другое слово — подчёркнуто, лишнее — серым, пропуск — отметка */
function SaidWords({ words }) {
  return words.map((w, k) => (
    <span key={k}>
      {k > 0 && ' '}
      {w.op === 'ok' && w.hyp}
      {w.op === 'sub' && (
        <mark className="said-err" title={`нужно «${w.ref}»`}>
          {w.hyp}
        </mark>
      )}
      {w.op === 'ins' && (
        <mark className="said-extra" title="лишнее слово">
          {w.hyp}
        </mark>
      )}
      {w.op === 'del' && (
        <span className="said-miss" title={`пропущено «${w.ref}»`}>
          …
        </span>
      )}
    </span>
  ))
}

/** Реплика диалога: персонаж спрашивает → ученик отвечает (с ошибками) → «как говорят» и почему */
function Turn({ turn: t, character }) {
  const read = t.type === 'read_aloud'
  const fix = (t.hints || []).find((h) => h.kind === 'fix')
  const perfect = t.status === 'done' && t.ok && !fix
  const name = character?.name || 'Собеседник'
  let said
  if (t.status === 'missed') said = <span className="muted">Ответа нет — шаг пропущен</span>
  else if (t.status === 'pending') said = <span className="muted">Проверяем…</span>
  else if (isFailed(t)) said = <span className="muted">Ответ не проверен</span>
  else if (!t.transcript) said = <span className="muted">Речь не распознана</span>
  else
    said = (
      <>
        «{read && t.words?.length ? <SaidWords words={t.words} /> : <MarkedText text={t.transcript} marks={t.review?.errors} />}»
      </>
    )

  return (
    <div className="dlg">
      <div className="dlg-row">
        <span className="dlg-ava" title={name}>
          {character?.avatar_url ? <img src={character.avatar_url} alt="" /> : name.slice(0, 1).toUpperCase()}
        </span>
        <div className="dlg-bubble them">
          <span className="t-small muted">{read ? `${name} · прочитайте вслух` : name}</span>
          <b>{t.prompt_kz}</b>
          {t.prompt_ru && <span className="t-small muted">{t.prompt_ru}</span>}
        </div>
      </div>

      <div className="dlg-row me">
        <div className={`dlg-bubble me ${perfect ? 'ok' : ''} ${t.status === 'done' && !t.ok ? 'warn' : ''}`}>
          <div className="row" style={{ justifyContent: 'space-between', gap: 8 }}>
            <span className="t-small muted">Вы {read ? 'прочитали' : 'ответили'}</span>
            {t.score != null && <Badge tone={t.ok ? 'green' : 'amber'}>{t.score}</Badge>}
          </div>
          <span>{said}</span>
          {perfect && (
            <span className="t-small c-green row" style={{ gap: 6 }}>
              <Icon name="check" size={14} /> {read ? 'Отлично, без ошибок' : 'Ответ засчитан'}
            </span>
          )}
          {t.status === 'done' && t.letter_errors?.length > 0 && (
            <div className="row" style={{ flexWrap: 'wrap', gap: 6 }}>
              {t.letter_errors.map((e, k) => (
                <span
                  key={k}
                  className="letter-err"
                  title={`в слове «${e.word}» ${e.score != null ? `звук «${e.letter}» на ${e.score} из 100` : `прозвучало «${e.said}»`}`}
                >
                  <b>{e.letter}</b> → {e.got || (e.score != null ? 'неточно' : '—')} <span className="muted">· {e.word}</span>
                </span>
              ))}
            </div>
          )}
          {t.status === 'done' && t.phones?.length > 0 && <PhoneLine phones={t.phones} />}
          {isFailed(t) && <div className="turn-fix turn-failed t-small">{t.error || 'Ответ не удалось проверить.'}</div>}
        </div>
      </div>

      {t.status !== 'pending' && !isFailed(t) && <HowToSay turn={t} fix={fix} perfect={perfect} />}
    </div>
  )
}

/** Эталон по звукам: каждая буква окрашена по баллу фонемной модели (красный < 50, жёлтый < 80) */
function PhoneLine({ phones }) {
  const words = []
  for (const p of phones) {
    const w = (words[p.w] ||= { word: p.word, at: {} })
    const prev = w.at[p.pos]
    w.at[p.pos] = prev == null ? p : prev.score <= p.score ? prev : p // у буквы «у» два звука — худший
  }
  return (
    <div className="phone-line" aria-label="Оценка каждого звука">
      {words.filter(Boolean).map((w, i) => (
        <span key={i} className="phone-word">
          {[...w.word].map((ch, k) => {
            const p = w.at[k]
            const tone = !p ? '' : p.score < 50 ? 'bad' : p.score < 80 ? 'mid' : ''
            return (
              <span
                key={k}
                className={`phone ${tone}`}
                title={p ? `«${ch}»: ${p.score} из 100${p.heard_letter ? ` · похоже на «${p.heard_letter}»` : ''}` : undefined}
              >
                {ch}
              </span>
            )
          })}
        </span>
      ))}
      <span className="t-small muted phone-legend">звуки: красным — ошибка, жёлтым — неточно</span>
    </div>
  )
}

/** «Как говорят»: для чтения — эталон с отмеченными ошибками, для вопроса — примеры ответов учителя */
function HowToSay({ turn: t, fix, perfect }) {
  if (t.type === 'read_aloud') {
    if (perfect) return null
    return (
      <div className="turn-fix dlg-say">
        <b className="c-amber">Как говорят: {t.words?.length ? <WordDiff words={t.words} /> : t.prompt_kz}</b>
        <span className="t-small" style={{ color: '#92400e' }}>
          {fix?.text || 'Сравните со своим ответом и прочитайте ещё раз — медленнее, чётко проговаривая окончания.'}
        </span>
      </div>
    )
  }
  const review = t.review
  if (review) return <ReviewSay turn={t} review={review} />
  if (!t.examples?.length && !fix) return null
  const [first, ...rest] = t.examples || []
  return (
    <div className={`dlg-say ${t.ok ? 'turn-examples' : 'turn-fix'}`}>
      {first && (
        <b className={t.ok ? '' : 'c-amber'}>
          {t.ok ? 'Ещё так говорят' : 'Как говорят'}: «{first}»
        </b>
      )}
      {rest.map((ex) => (
        <span key={ex} className="t-small">
          или «{ex}»
        </span>
      ))}
      {!t.ok && fix && (
        <span className="t-small" style={{ color: '#92400e' }}>
          {fix.text}
        </span>
      )}
    </div>
  )
}

const norm = (x) => (x || '').toLowerCase().replace(/[^\p{L}\p{N}\s-]/gu, '').replace(/\s+/g, ' ').trim()

/** Ответ на вопрос, проверенный LLM: исправленный вариант, ошибки с объяснением, примеры учителя */
function ReviewSay({ turn: t, review }) {
  const same = norm(review.corrected) === norm(t.transcript)
  const clean = !review.errors.length && same
  return (
    <div className={`dlg-say ${clean ? 'turn-examples' : 'turn-fix'}`}>
      {clean ? (
        <span className="t-small c-green row" style={{ gap: 6 }}>
          <Icon name="check" size={14} /> Грамматика и слова — без ошибок
        </span>
      ) : (
        <b className="c-amber">Как говорят: «{review.corrected}»</b>
      )}
      {review.errors.map((e, k) => (
        <span key={k} className="t-small review-err">
          <s>{e.wrong}</s> → <b>{e.right}</b>
          {e.why && <span style={{ color: '#92400e' }}> — {e.why}</span>}
        </span>
      ))}
      {review.comment && <span className="t-small muted">{review.comment}</span>}
      {t.examples?.length > 0 && (
        <span className="t-small muted">
          Ещё так говорят: {t.examples.map((ex) => `«${ex}»`).join(' или ')}
        </span>
      )}
    </div>
  )
}

/** Текст с подчёркнутыми фрагментами (ошибки из проверки LLM; поиск без учёта регистра) */
function MarkedText({ text, marks }) {
  const parts = (marks || []).map((m) => m.wrong).filter(Boolean)
  if (!parts.length) return text
  const esc = parts.map((x) => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  const re = new RegExp(`(${esc.join('|')})`, 'giu')
  return text.split(re).map((piece, k) =>
    k % 2 ? (
      <mark key={k} className="said-err">
        {piece}
      </mark>
    ) : (
      piece
    ),
  )
}

// Эталон по словам: жёлтым — прозвучало другое слово, красным — пропущено (лишние слова не показываем)
function WordDiff({ words }) {
  return words
    .filter((w) => w.op !== 'ins')
    .map((w, k) => (
      <span key={k}>
        {k > 0 && ' '}
        <span className={`wd-${w.op}`} title={w.op === 'sub' ? `прозвучало «${w.hyp}»` : w.op === 'del' ? 'пропущено' : undefined}>
          {w.ref}
        </span>
      </span>
    ))
}

function plural(n, one, few, many) {
  const m10 = n % 10
  const m100 = n % 100
  if (m10 === 1 && m100 !== 11) return one
  if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return few
  return many
}

const fmtSec = (s) => `${(s || 0).toFixed(1).replace('.', ',')} с`

function DemoReport({ lesson }) {
  const r = DEMO_REPORT
  return (
    <Player wide lesson={lesson} stepId="call" title="Разбор звонка" sub={`Урок ${lesson.code} · ${lesson.title}`}>
      <div className="report-grid">
        <div className="col">
          <DemoNote>Это учебный звонок: у урока ещё нет сценария на сервере, поэтому разбор — пример из макета.</DemoNote>
          <div className="score-card">
            <div className="score-ring">
              <b>{r.score}</b>
              <span className="t-small" style={{ opacity: 0.85 }}>
                из 100
              </span>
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
          <Button kind="secondary" size="l" block icon="repeat" to={`/lessons/${lesson.id}/call`}>
            Позвонить ещё раз
          </Button>
        </div>
      </div>
    </Player>
  )
}

// ---------------------------------------------------------------- история

// /calls — история звонков (Figma «Ученик · Звонки»): с сервера; если сервер недоступен — из браузера
export function CallsPage() {
  const { user } = useAuth()
  const [calls, setCalls] = useState(null)
  const [offline, setOffline] = useState(false)

  useEffect(() => {
    api
      .calls()
      .then((list) =>
        setCalls(
          list.map((c) => ({
            id: c.id,
            lessonId: c.lesson_id,
            title: c.title || 'Урок',
            at: c.started_at,
            score: c.score,
            status: c.status,
          })),
        ),
      )
      .catch(() => {
        setOffline(true)
        setCalls(loadCalls(user.id).map((c) => ({ ...c, id: c.callId, status: 'finished' })))
      })
  }, [user.id])

  return (
    <>
      <TopBar title="Звонки" sub="Разговор с персонажем в конце каждого урока" />
      <div className="content">
        <div className="grow">
          {offline && <DemoNote>Нет связи с сервером — показана история из этого браузера.</DemoNote>}
          {!offline && <SpeakingProgress />}
          {!offline && calls?.length > 0 && <h2 className="t-h2">История звонков</h2>}
          {calls === null ? (
            <Spinner />
          ) : calls.length === 0 ? (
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
                  {calls.map((c, k) => (
                    <tr key={c.id || k}>
                      <td>
                        <b>{c.title}</b>
                        {c.answers != null && <div className="t-small muted">{c.answers} ответов</div>}
                      </td>
                      <td className="hide-sm muted">
                        {new Date(c.at).toLocaleString('ru', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}
                      </td>
                      <td>
                        {c.status === 'active' ? (
                          <Badge tone="neutral">не завершён</Badge>
                        ) : c.score != null ? (
                          <Badge tone="green">{c.score} / 100</Badge>
                        ) : (
                          <Badge tone="blue">{c.id ? 'готовится' : 'учебный'}</Badge>
                        )}
                      </td>
                      <td style={{ textAlign: 'right' }}>
                        {c.lessonId && c.status !== 'active' && (
                          <Link to={`/lessons/${c.lessonId}/call/report${c.id ? `?call=${c.id}` : ''}`} className="link">
                            Разбор
                          </Link>
                        )}
                      </td>
                    </tr>
                  ))}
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
