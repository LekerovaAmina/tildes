import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { errorText, panelApi } from '../../api/client.js'
import Icon from '../../components/Icon.jsx'
import { Badge, Loading, PageHead, formatWhen, move, useCrumbs, useDragSort, useFlash, useLoad } from '../ui.jsx'
import { lessonCrumbs } from './crumbs.js'

// Сценарий звонка урока: персонаж и его реплики (прочитать вслух / ответить на вопрос).
// API: GET/PUT /api/panel/lessons/{id}/scenario/ (backend/speaking/panel.py), список — GET /api/panel/scenarios/.
// Вопросы персонажа озвучиваются при сохранении (backend/speaking/tts.py → ai-service): статус у каждого вопроса.

const TYPES = {
  read_aloud: { label: 'Прочитать вслух', hint: 'Ученик читает фразу, ИИ сравнивает с эталоном' },
  question: { label: 'Вопрос', hint: 'Ученик отвечает своими словами — засчитывается ответ от 2 слов' },
}
const MAX_STEPS = 30
const TTS_POLL_MS = 3000
const TTS_POLL_LIMIT = 40 // ~2 мин: дольше — значит, воркер не запущен

/** Озвучка шагов по сохранённым данным: {id: {tts_status, tts_error, voice_url, text_kz}}; пока есть pending — опрос */
function useVoices(lessonId, data) {
  const [voices, setVoices] = useState({})
  const [stalled, setStalled] = useState(false)
  useEffect(() => {
    if (!data?.exists) return setVoices({})
    const fromSteps = (steps) => Object.fromEntries(steps.map((st) => [st.id, st]))
    setVoices(fromSteps(data.steps))
    setStalled(false)
    if (!data.steps.some((st) => st.tts_status === 'pending')) return
    let n = 0
    const t = setInterval(async () => {
      n += 1
      try {
        const fresh = await panelApi.scenario(lessonId) // только статусы озвучки: правки в форме не трогаем
        setVoices(fromSteps(fresh.steps))
        if (!fresh.steps.some((st) => st.tts_status === 'pending')) clearInterval(t)
      } catch {
        /* следующая попытка */
      }
      if (n >= TTS_POLL_LIMIT) {
        clearInterval(t)
        setStalled(true)
      }
    }, TTS_POLL_MS)
    return () => clearInterval(t)
  }, [lessonId, data])
  return { voices, setVoices, stalled }
}

/** Голос вопроса в карточке: что услышит ученик, или почему пока не услышит */
function VoiceState({ step, saved, stalled }) {
  if (step.type !== 'question') return null
  if (!saved || saved.text_kz !== step.text_kz || saved.type !== step.type)
    return <small className="p-muted p-scn-voice">Озвучка появится после сохранения</small>
  if (saved.audio_id && saved.voice_url)
    return (
      <div className="p-scn-voice">
        <small className="p-muted">Своя запись</small>
        <audio src={saved.voice_url} controls preload="none" />
      </div>
    )
  if (saved.tts_status === 'ready' && saved.voice_url)
    return (
      <div className="p-scn-voice">
        <small className="p-muted">Голос персонажа (синтез)</small>
        <audio src={saved.voice_url} controls preload="none" />
      </div>
    )
  if (saved.tts_status === 'pending')
    return (
      <small className={`p-scn-voice ${stalled ? 'p-err' : 'p-muted'}`}>
        {stalled ? 'Озвучка не готова — проверьте, что запущен ИИ-воркер (ai-worker)' : 'Озвучивается…'}
      </small>
    )
  if (saved.tts_status === 'failed')
    return <small className="p-scn-voice p-err">Озвучка не удалась: {saved.tts_error || 'ошибка синтеза'}. Ученик увидит вопрос текстом.</small>
  // сохранён до появления озвучки — ученик видит вопрос текстом, пока не нажмут «Озвучить заново»
  return <small className="p-muted p-scn-voice">Без голоса — нажмите «Озвучить заново» справа</small>
}
const MAX_EXAMPLES = 5
const newStep = (type = 'question') => ({
  type,
  text_kz: '',
  text_ru: '',
  expected_text: '',
  example_answers: type === 'question' ? [''] : [],
  max_seconds: type === 'question' ? 30 : 20,
})

// Шаги без лишних полей — для сравнения «есть несохранённые изменения» и для PUT
const pack = (s) => ({
  title: s.title,
  intro: s.intro,
  character_id: s.character_id ? Number(s.character_id) : null,
  steps: s.steps.map(({ id, type, text_kz, text_ru, expected_text, example_answers, max_seconds, audio_id }) => ({
    ...(id ? { id } : {}),
    type,
    text_kz,
    text_ru,
    expected_text,
    example_answers: (example_answers || []).filter((a) => a.trim()),
    max_seconds: Number(max_seconds) || 60,
    audio_id: audio_id ?? null,
  })),
})

export default function ScenarioEditor() {
  const { id } = useParams()
  const { data, setData, error, reload } = useLoad(() => panelApi.scenario(id), [id])
  const [s, setS] = useState(null)
  const [busy, setBusy] = useState(false)
  const [savedAt, setSavedAt] = useState(null)
  const [flash, showFlash] = useFlash()
  const { voices, setVoices, stalled } = useVoices(id, data)
  useCrumbs(lessonCrumbs(data?.lesson, id, 'Сценарий звонка'))

  useEffect(() => {
    if (data) setS({ ...data, character_id: data.character_id ?? '', steps: data.exists ? data.steps : [newStep('read_aloud'), newStep('question')] })
  }, [data])

  const drag = useDragSort((from, to) => setS((x) => ({ ...x, steps: move(x.steps, from, to) })))

  if (!data || !s) return <Loading error={error} onRetry={reload} />

  const set = (k) => (e) => setS((x) => ({ ...x, [k]: e.target.value }))
  const setStep = (i, k) => (e) => setS((x) => ({ ...x, steps: x.steps.map((st, j) => (j === i ? { ...st, [k]: e.target.value } : st)) }))
  const addStep = (type) => setS((x) => ({ ...x, steps: [...x.steps, newStep(type)] }))
  const delStep = (i) => setS((x) => ({ ...x, steps: x.steps.filter((_, j) => j !== i) }))
  const patchStep = (i, fn) => setS((x) => ({ ...x, steps: x.steps.map((st, j) => (j === i ? fn(st) : st)) }))
  const examples = (st) => (st.example_answers?.length ? st.example_answers : [''])
  const setExample = (i, k) => (e) => patchStep(i, (st) => ({ ...st, example_answers: examples(st).map((a, j) => (j === k ? e.target.value : a)) }))
  const addExample = (i) => patchStep(i, (st) => ({ ...st, example_answers: [...examples(st), ''] }))
  const delExample = (i, k) => patchStep(i, (st) => ({ ...st, example_answers: examples(st).filter((_, j) => j !== k) }))

  const published = data.exists && data.status === 'published'
  const dirty = !data.exists || JSON.stringify(pack(s)) !== JSON.stringify(pack({ ...data, character_id: data.character_id ?? '' }))
  const empty = s.steps.filter((st) => !st.text_kz.trim()).length
  const character = data.characters.find((c) => String(c.id) === String(s.character_id))
  const lessonDraft = data.lesson.status !== 'published'

  const save = async (status, okText) => {
    if (empty) return showFlash(`Заполните текст по-казахски в ${empty === 1 ? 'одной реплике' : `${empty} репликах`}`, 'error')
    setBusy(true)
    try {
      const res = await panelApi.saveScenario(id, { ...pack(s), status })
      setData(res)
      setSavedAt(new Date().toISOString())
      showFlash(okText)
    } catch (e) {
      showFlash(errorText(e), 'error')
    } finally {
      setBusy(false)
    }
  }

  const voiced = data.exists && data.steps.some((st) => st.type === 'question' && !st.audio_id)
  const revoice = async () => {
    setBusy(true)
    try {
      const res = await panelApi.revoiceScenario(id)
      setVoices(Object.fromEntries(res.steps.map((st) => [st.id, st])))
      if (!dirty) setData(res) // форма не менялась — заодно запустится опрос статусов
      showFlash('Озвучка заказана заново')
    } catch (e) {
      showFlash(errorText(e), 'error')
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <PageHead title="Сценарий звонка" sub={`Урок ${data.lesson.letter} · ${data.lesson.title_kz} — разговор с персонажем в конце урока`}>
        {flash}
        {data.exists ? <Badge status={data.status} /> : <Badge tone="gray">Ещё не создан</Badge>}
        <button className="p-btn p-btn-primary" onClick={() => save(published ? 'published' : 'draft', 'Сохранено')} disabled={busy || !dirty || !s.steps.length}>
          {published ? 'Сохранить' : 'Сохранить черновик'}
        </button>
        {published ? (
          <button className="p-btn" onClick={() => save('draft', 'Снят с публикации — ученики видят учебный звонок')} disabled={busy}>
            Снять с публикации
          </button>
        ) : (
          <button className="p-btn" onClick={() => save('published', 'Опубликован — ученики звонят по этому сценарию')} disabled={busy || !s.steps.length}>
            Опубликовать
          </button>
        )}
      </PageHead>

      {(!published || lessonDraft) && (
        <div className="p-banner">
          <Icon name="eye" size={18} />
          <p>
            {lessonDraft ? (
              <>
                <b>Урок ещё не опубликован.</b> Ученики увидят звонок, когда будут опубликованы и урок, и сценарий.
              </>
            ) : (
              <>
                <b>{data.exists ? 'Черновик.' : 'Сценария пока нет.'}</b> Пока сценарий не опубликован, ученики проходят учебный звонок без проверки.
              </>
            )}
          </p>
          {data.exists && <span>Последнее сохранение: {formatWhen(savedAt || data.updated_at)}</span>}
        </div>
      )}

      <div className="p-grid-editor">
        <div className="p-stack">
          <section className="p-card">
            <h2>Звонок</h2>
            <div className="p-form-2">
              <label className="p-field">
                <span>Название</span>
                <input value={s.title} onChange={set('title')} placeholder={data.lesson.title_kz} maxLength={200} />
              </label>
              <label className="p-field">
                <span>Персонаж</span>
                <select value={s.character_id} onChange={set('character_id')}>
                  <option value="">Без персонажа</option>
                  {data.characters.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <label className="p-field">
              <span>Вступление</span>
              <textarea rows={2} value={s.intro} onChange={set('intro')} placeholder="Сәлем! Бүгін көңіл-күй туралы сөйлесейік." />
            </label>
            <p className="p-muted p-small">
              Пустое название — берётся название урока. Новых персонажей добавляет админ в Django-админке («Персонажи»).
            </p>
          </section>

          <section className="p-card">
            <div className="p-card-head">
              <div>
                <h2>Реплики персонажа</h2>
                <p className="p-muted">Ученик отвечает голосом по порядку. Порядок — перетаскиванием</p>
              </div>
              <span className="p-label">
                {s.steps.length} из {MAX_STEPS}
              </span>
            </div>
            <div className="p-scn-steps">
              {s.steps.map((st, i) => (
                <div key={st.id || `new-${i}`} className="p-scn-step" {...drag(i)}>
                  <span className="p-grip">
                    <Icon name="grip" size={16} />
                  </span>
                  <span className="p-block-num">{i + 1}</span>
                  <div className="p-scn-body">
                    <div className="p-scn-top">
                      <select value={st.type} onChange={setStep(i, 'type')} aria-label="Тип реплики">
                        {Object.entries(TYPES).map(([k, t]) => (
                          <option key={k} value={k}>
                            {t.label}
                          </option>
                        ))}
                      </select>
                      <label className="p-scn-secs">
                        до
                        <input type="number" min={5} max={60} value={st.max_seconds} onChange={setStep(i, 'max_seconds')} aria-label="Секунд на ответ" />
                        сек
                      </label>
                      <small className="p-muted">{TYPES[st.type].hint}</small>
                    </div>
                    <VoiceState step={st} saved={st.id ? voices[st.id] : null} stalled={stalled} />
                    <div className="p-form-2">
                      <label className="p-field">
                        <span>{st.type === 'read_aloud' ? 'Фраза для чтения' : 'Вопрос'} (қазақша)</span>
                        <input value={st.text_kz} onChange={setStep(i, 'text_kz')} className={st.text_kz.trim() ? '' : 'p-invalid'} />
                      </label>
                      <label className="p-field">
                        <span>Перевод</span>
                        <input value={st.text_ru} onChange={setStep(i, 'text_ru')} />
                      </label>
                    </div>
                    {st.type === 'read_aloud' ? (
                      <label className="p-field">
                        <span>Эталон для проверки</span>
                        <input value={st.expected_text} onChange={setStep(i, 'expected_text')} placeholder={st.text_kz || 'Как фраза для чтения'} />
                      </label>
                    ) : (
                      <div className="p-field">
                        <span>Примеры ответов</span>
                        {examples(st).map((a, k) => (
                          <div key={k} className="p-scn-example">
                            <input value={a} onChange={setExample(i, k)} placeholder={k ? 'Ещё один пример' : 'Например: Музыка менің көңіл-күйімді көтереді.'} aria-label={`Пример ответа ${k + 1}`} />
                            {examples(st).length > 1 && (
                              <button className="p-icon-btn" onClick={() => delExample(i, k)} aria-label="Удалить пример">
                                <Icon name="x" size={14} />
                              </button>
                            )}
                          </div>
                        ))}
                        <div className="p-scn-example-foot">
                          <small className="p-muted">Ученик увидит их в разборе звонка. Необязательно</small>
                          {examples(st).length < MAX_EXAMPLES && (
                            <button className="p-link p-small" onClick={() => addExample(i)}>
                              + ещё пример
                            </button>
                          )}
                        </div>
                      </div>
                    )}
                  </div>
                  <button className="p-icon-btn" onClick={() => delStep(i)} aria-label="Удалить реплику">
                    <Icon name="trash" size={16} />
                  </button>
                </div>
              ))}
              {!s.steps.length && <p className="p-muted p-empty-line">Реплик нет — добавьте хотя бы одну</p>}
            </div>
            <div className="row" style={{ gap: 8 }}>
              <button className="p-btn p-btn-sm p-btn-add" onClick={() => addStep('read_aloud')} disabled={s.steps.length >= MAX_STEPS}>
                <Icon name="plus" size={16} /> Прочитать вслух
              </button>
              <button className="p-btn p-btn-sm p-btn-add" onClick={() => addStep('question')} disabled={s.steps.length >= MAX_STEPS}>
                <Icon name="plus" size={16} /> Вопрос
              </button>
            </div>
          </section>
        </div>

        <aside className="p-card p-preview">
          <span className="p-label">Так увидит ученик</span>
          <div className="p-scn-char">
            <span className="p-scn-avatar">
              {character?.avatar_url ? <img src={character.avatar_url} alt="" /> : (character?.name || '?')[0]}
            </span>
            <b>{character?.name || 'Персонаж'}</b>
            {character?.description && <small className="p-muted">{character.description}</small>}
          </div>
          {s.intro && <p className="p-preview-text">{s.intro}</p>}
          <ol className="p-scn-list">
            {s.steps.map((st, i) => (
              <li key={i}>
                <small>{TYPES[st.type].label}</small>
                {st.text_kz || <span className="p-muted">—</span>}
                {st.type === 'question' && examples(st).some((a) => a.trim()) && (
                  <small className="p-scn-ex">Например: {examples(st).find((a) => a.trim())}</small>
                )}
              </li>
            ))}
          </ol>
          {voiced && (
            <button className="p-btn p-btn-sm" onClick={revoice} disabled={busy} title="Синтезировать голос всех вопросов заново">
              <Icon name="volume" size={14} /> Озвучить заново
            </button>
          )}
          {data.exists && data.status === 'published' && !lessonDraft && (
            <a href={`/lessons/${id}/call`} target="_blank" rel="noreferrer" className="p-btn p-btn-sm">
              <Icon name="phone" size={14} /> Открыть звонок
            </a>
          )}
        </aside>
      </div>
    </>
  )
}

// «Сценарии звонков» в меню панели: все сценарии по урокам
export function ScenarioList() {
  useCrumbs([{ label: 'Админ-панель', to: '/admin' }, { label: 'Сценарии звонков' }])
  const { data, error, reload } = useLoad(() => panelApi.scenarios(), [])
  if (!data) return <Loading error={error} onRetry={reload} />
  return (
    <>
      <PageHead title="Сценарии звонков" sub="Разговор с персонажем в конце урока. Новый сценарий создаётся в конструкторе урока" />
      {data.length ? (
        <section className="p-card p-table-wrap">
          <table className="p-table">
            <thead>
              <tr>
                <th style={{ minWidth: 240 }}>Звонок</th>
                <th>Персонаж</th>
                <th>Реплик</th>
                <th>Статус</th>
                <th>Изменён</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {data.map((r) => (
                <tr key={r.lesson_id}>
                  <td>
                    <b>{r.title}</b>
                    <br />
                    <small className="p-muted">
                      {r.lesson.level_code} · модуль {r.lesson.module_number} · урок {r.lesson.letter} · {r.lesson.title_kz}
                    </small>
                  </td>
                  <td>{r.character || '—'}</td>
                  <td>{r.steps}</td>
                  <td>
                    <Badge status={r.status} />
                  </td>
                  <td className="p-muted" style={{ whiteSpace: 'nowrap' }}>
                    {formatWhen(r.updated_at)}
                  </td>
                  <td>
                    <Link to={`/admin/lessons/${r.lesson_id}/scenario`} className="p-btn p-btn-sm">
                      <Icon name="pen" size={14} /> Редактировать
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      ) : (
        <section className="p-card p-empty">
          <Icon name="phone" size={28} />
          <h2>Сценариев пока нет</h2>
          <p className="p-muted">
            Откройте урок в разделе <Link to="/admin/levels">«Уровни и уроки»</Link> и нажмите «Создать сценарий» в карточке «Звонок с
            персонажем».
          </p>
        </section>
      )}
    </>
  )
}
