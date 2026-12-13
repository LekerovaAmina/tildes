import { useEffect, useMemo, useState } from 'react'
import { api, errorText, panelApi } from '../../api/client.js'
import Icon from '../../components/Icon.jsx'
import { Avatar, Badge as UiBadge, Button, DemoNote, Field, RoleBadge } from '../../components/ui.jsx'
import { useAuth } from '../../store/auth.jsx'
import { Loading, Modal, PageHead, formatWhen, useCrumbs, useLoad } from '../ui.jsx'

// Figma «Админ · Пользователи», «Карточка пользователя», «Смена роли», «Онлайн», «Журнал действий».
// API (только админ): GET /api/panel/users/, …/users/{id}/, PATCH …/users/{id}/role/, GET /api/panel/online/.
// Упрощение к демо: без пагинации (до 200 строк) и без фильтра по региону. Журнал — пока демо (задача 21).

const ROLES = [
  { id: 'student', title: 'Ученик', text: 'Проходит уроки, видит свой прогресс и рейтинг' },
  { id: 'teacher', title: 'Учитель', text: 'Создаёт и публикует уроки в админ-панели' },
  { id: 'admin', title: 'Админ', text: 'Всё, что учитель, плюс пользователи, роли и журнал' },
]
const roleTitle = (r) => ROLES.find((x) => x.id === r)?.title || r
const date = (iso) => (iso ? new Date(iso).toLocaleDateString('ru-RU') : '—')
const seen = (u) => (u.online ? 'онлайн' : u.last_seen_at ? formatWhen(u.last_seen_at) : 'не заходил(а)')
const ONLINE_REFRESH = 30_000 // список «Онлайн» обновляется сам раз в 30 секунд

function Drawer({ id, onClose, onChanged }) {
  const me = useAuth().user
  const { data: user, error, reload, setData } = useLoad(() => panelApi.user(id), [id])
  const [role, setRole] = useState(null)
  const [confirm, setConfirm] = useState(false)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [reset, setReset] = useState('') // '' | sending | sent | текст ошибки

  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && !confirm && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [confirm, onClose])

  const chosen = role || user?.role
  const isMe = user && me && user.id === me.id

  const saveRole = async () => {
    setSaving(true)
    setSaveError('')
    try {
      const fresh = await panelApi.setUserRole(user.id, chosen)
      setData(fresh)
      setRole(null)
      onChanged(fresh)
      setConfirm(false)
    } catch (e) {
      setSaveError(errorText(e))
    } finally {
      setSaving(false)
    }
  }

  const sendReset = async () => {
    setReset('sending')
    try {
      await api.passwordReset(user.email)
      setReset('sent')
    } catch (e) {
      setReset(errorText(e))
    }
  }

  return (
    <>
      <div className="p-side-backdrop" style={{ display: 'block', zIndex: 60 }} onClick={onClose} />
      <aside className="drawer" aria-label="Карточка пользователя">
        <div className="row-between">
          <h2 className="t-h2">Пользователь</h2>
          <button className="icon-btn" onClick={onClose} aria-label="Закрыть">
            <Icon name="x" size={18} />
          </button>
        </div>
        {!user ? (
          <Loading error={error} onRetry={reload} />
        ) : (
          <>
            <div className="row" style={{ gap: 16 }}>
              <Avatar name={user.name} size={64} />
              <div className="grow">
                <b className="t-h3">{user.name}</b>
                <div className="muted">{user.email}</div>
                <div className="row" style={{ gap: 8, marginTop: 6, flexWrap: 'wrap' }}>
                  <RoleBadge role={user.role} />
                  {user.online ? <UiBadge tone="green">онлайн</UiBadge> : <UiBadge tone="neutral">был(а): {seen(user)}</UiBadge>}
                  {!user.is_active && <UiBadge tone="red">отключён</UiBadge>}
                </div>
              </div>
            </div>
            <div className="stats-grid">
              <div className="ui-stat">
                <b>{user.level || '—'}</b>
                <span>уровень</span>
              </div>
              <div className="ui-stat">
                <b>{user.points.toLocaleString('ru')}</b>
                <span>баллов</span>
              </div>
              <div className="ui-stat">
                <b>{user.region_label || '—'}</b>
                <span>регион</span>
              </div>
              <div className="ui-stat">
                <b>{date(user.date_joined)}</b>
                <span>регистрация</span>
              </div>
              <div className="ui-stat">
                <b>{user.active_days}</b>
                <span>дней занятий</span>
              </div>
              <div className="ui-stat">
                <b>{date(user.last_active_day)}</b>
                <span>последнее занятие</span>
              </div>
            </div>
            {!user.has_password && (
              <div className="info-note">
                <Icon name="key" size={18} /> Входит только через Google — пароля нет
              </div>
            )}

            <div className="col" style={{ gap: 8 }}>
              <b>Роль</b>
              {ROLES.map((r) => (
                <label key={r.id} className={`role-opt ${chosen === r.id ? 'on' : ''}`}>
                  <input type="radio" name="role" checked={chosen === r.id} disabled={isMe} onChange={() => setRole(r.id)} />
                  <span>
                    <b>{r.title}</b>
                    <br />
                    <span className="t-small muted">{r.text}</span>
                  </span>
                </label>
              ))}
              {isMe && <span className="t-small muted">Свою роль сменить нельзя — попросите другого администратора.</span>}
            </div>
            <Button size="l" block disabled={isMe || chosen === user.role} onClick={() => setConfirm(true)}>
              Сменить роль
            </Button>
            <Button kind="secondary" size="l" block icon="key" disabled={reset === 'sending' || reset === 'sent'} onClick={sendReset}>
              {reset === 'sending' ? 'Отправляем…' : reset === 'sent' ? 'Ссылка отправлена на email' : 'Отправить ссылку для сброса пароля'}
            </Button>
            {reset && !['sending', 'sent'].includes(reset) && <p className="error-text">{reset}</p>}

            {user.history.length > 0 && (
              <div className="col" style={{ gap: 6 }}>
                <b>История</b>
                {user.history.map((h, i) => (
                  <div key={i} className="t-small">
                    {h.what} <span className="muted">· {h.who}, {formatWhen(h.when)}</span>
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </aside>
      {confirm && user && (
        <Modal
          title="Сменить роль?"
          sub={`${user.name}: ${roleTitle(user.role)} → ${roleTitle(chosen)}`}
          onClose={() => !saving && setConfirm(false)}
          footer={
            <>
              <Button kind="secondary" disabled={saving} onClick={() => setConfirm(false)}>
                Отмена
              </Button>
              <Button disabled={saving} onClick={saveRole}>
                {saving ? 'Сохраняем…' : 'Подтвердить'}
              </Button>
            </>
          }
        >
          <div className="demo-note" style={{ margin: '0 0 8px' }}>
            <span>
              {chosen === 'student'
                ? 'Пользователь потеряет доступ к админ-панели.'
                : chosen === 'admin'
                  ? 'Админ может менять роли других и видеть журнал действий.'
                  : 'Учитель сможет создавать и публиковать уроки.'}{' '}
              Действие запишется в журнал.
            </span>
          </div>
          {saveError && <p className="error-text">{saveError}</p>}
        </Modal>
      )}
    </>
  )
}

function useDebounced(value, ms = 300) {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return v
}

export function Users() {
  useCrumbs([{ label: 'Админ-панель', to: '/admin' }, { label: 'Пользователи' }])
  const [q, setQ] = useState('')
  const [role, setRole] = useState('')
  const query = useDebounced(q.trim())
  const { data, error, reload, setData } = useLoad(() => panelApi.users({ q: query, role }), [query, role])
  const [sel, setSel] = useState(null)

  const list = data?.results || []
  // Роль сменили в карточке: обновляем строку; если она больше не подходит под фильтр — убираем
  const onChanged = (u) =>
    setData((d) => {
      const results = d.results.map((x) => (x.id === u.id ? { ...x, role: u.role } : x)).filter((x) => !role || x.role === role)
      return { ...d, results, count: d.count - (d.results.length - results.length) }
    })

  const sub = useMemo(() => (data ? `${data.count} аккаунтов · ${data.online} онлайн` : 'Загружаем…'), [data])

  return (
    <>
      <PageHead title="Пользователи" sub={sub} />
      <section className="p-card" style={{ marginTop: 16 }}>
        <div className="filters" style={{ gridTemplateColumns: '2fr 1fr' }}>
          <Field icon="search" placeholder="Имя или email" value={q} onChange={(e) => setQ(e.target.value)} />
          <Field select value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="">Все роли</option>
            {ROLES.map((r) => (
              <option key={r.id} value={r.id}>
                {r.title}
              </option>
            ))}
          </Field>
        </div>
        {!data ? (
          <Loading error={error} onRetry={reload} />
        ) : (
          <div className="p-table-wrap">
            <table className="p-table">
              <thead>
                <tr>
                  <th>Пользователь</th>
                  <th>Роль</th>
                  <th className="hide-sm">Уровень</th>
                  <th className="hide-sm">Регион</th>
                  <th>Баллы</th>
                  <th className="hide-sm">Активность</th>
                </tr>
              </thead>
              <tbody>
                {list.map((u) => (
                  <tr key={u.id} className={sel === u.id ? 'active' : ''} onClick={() => setSel(u.id)} style={{ cursor: 'pointer' }}>
                    <td>
                      <span className="row" style={{ gap: 10 }}>
                        <span style={{ position: 'relative' }}>
                          <Avatar name={u.name} size={36} />
                          {u.online && <i className="online-dot" />}
                        </span>
                        <span>
                          <b>{u.name}</b>
                          {!u.is_active && <span className="t-small c-red"> · отключён</span>}
                          <br />
                          <span className="t-small muted">{u.email}</span>
                        </span>
                      </span>
                    </td>
                    <td>
                      <RoleBadge role={u.role} />
                    </td>
                    <td className="hide-sm">{u.level || '—'}</td>
                    <td className="hide-sm muted">{u.region_label || '—'}</td>
                    <td>
                      <b>{u.points.toLocaleString('ru')}</b>
                    </td>
                    <td className="hide-sm muted">{u.online ? <span className="c-green">онлайн</span> : seen(u)}</td>
                  </tr>
                ))}
                {list.length === 0 && (
                  <tr>
                    <td colSpan={6} className="p-muted">
                      Никого не нашлось
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
            {data.count > list.length && list.length > 0 && (
              <p className="p-muted p-small">Показаны первые {list.length} из {data.count} — уточните поиск.</p>
            )}
          </div>
        )}
      </section>
      {sel && <Drawer id={sel} onClose={() => setSel(null)} onChanged={onChanged} />}
    </>
  )
}

/** GET /api/panel/online/ с автообновлением */
function useOnline() {
  const state = useLoad(() => panelApi.online(), [])
  const { reload } = state
  useEffect(() => {
    const t = setInterval(reload, ONLINE_REFRESH)
    return () => clearInterval(t)
  }, [reload])
  return state
}

export function OnlineList({ users, compact }) {
  if (users.length === 0) return <p className="p-muted p-empty-line">Сейчас на сайте никого нет</p>
  return (
    <div className="col" style={{ gap: 4 }}>
      {users.map((u) => (
        <div key={u.id} className="lb-row">
          <span style={{ position: 'relative' }}>
            <Avatar name={u.name} size={32} />
            <i className="online-dot" />
          </span>
          <span className="grow">
            <b>{u.name}</b> {!compact && <RoleBadge role={u.role} />}
            <br />
            <span className="t-small muted">{compact ? roleTitle(u.role) : u.email}{u.level ? ` · ${u.level}` : ''}</span>
          </span>
          <span className="t-small muted">{formatWhen(u.last_seen_at)}</span>
        </div>
      ))}
    </div>
  )
}

/** Блок «Онлайн сейчас» на дашборде */
export function OnlineNow() {
  const { data, error, reload } = useOnline()
  if (!data) return <Loading error={error} onRetry={reload} />
  return (
    <>
      <OnlineList users={data.users.slice(0, 6)} compact />
      {(data.users.length > 6 || data.anonymous > 0) && (
        <p className="p-muted p-small">
          {data.users.length > 6 && `и ещё ${data.users.length - 6} · `}
          {data.anonymous > 0 && `гостей без аккаунта: ${data.anonymous}`}
        </p>
      )}
    </>
  )
}

export function Online() {
  useCrumbs([{ label: 'Админ-панель', to: '/admin' }, { label: 'Онлайн' }])
  const { data, error, reload } = useOnline()
  return (
    <>
      <PageHead title="Онлайн сейчас" sub="Кто был на сайте за последние 5 минут · обновляется каждые 30 секунд" />
      {!data ? (
        <Loading error={error} onRetry={reload} />
      ) : (
        <div className="p-grid-2-1" style={{ marginTop: 16 }}>
          <section className="p-card">
            <h2>Онлайн: {data.count}</h2>
            <OnlineList users={data.users} />
          </section>
          <section className="p-card">
            <h2>По ролям</h2>
            {ROLES.map((r) => (
              <div key={r.id} className="row-between">
                <span>{r.title}</span>
                <b>{data.by_role[r.id] || 0}</b>
              </div>
            ))}
            <div className="row-between">
              <span className="muted">Гости без аккаунта</span>
              <b>{data.anonymous}</b>
            </div>
          </section>
        </div>
      )}
    </>
  )
}

const AUDIT = [
  ['Амина Лекерова', 'сменила роль', 'Габит С.: ученик → учитель', 'role', '29.11 18:04'],
  ['Габит С.', 'опубликовал урок', '2.1 · Отбасы', 'publish', '29.11 17:40'],
  ['Габит С.', 'изменил сценарий', 'Звонок урока 1.2', 'update', '29.11 16:12'],
  ['Амина Лекерова', 'добавила слова', 'Урок 1.1 · +12 слов', 'create', '28.11 21:30'],
  ['Габит С.', 'удалил вопрос', 'Тест урока 1.3', 'delete', '28.11 19:05'],
]

export function Audit() {
  useCrumbs([{ label: 'Админ-панель', to: '/admin' }, { label: 'Журнал действий' }])
  return (
    <>
      <PageHead title="Журнал действий" sub="Кто, что и когда изменил (таблица audit_log)" />
      <DemoNote task="задача 21">Последние правки контента видны на дашборде; полный журнал с фильтрами — после API.</DemoNote>
      <section className="p-card" style={{ marginTop: 16 }}>
        <div className="p-table-wrap">
          <table className="p-table">
            <thead>
              <tr>
                <th>Кто</th>
                <th>Действие</th>
                <th>Объект</th>
                <th>Когда</th>
              </tr>
            </thead>
            <tbody>
              {AUDIT.map((r, i) => (
                <tr key={i}>
                  <td>
                    <span className="row" style={{ gap: 10 }}>
                      <Avatar name={r[0]} size={28} /> {r[0]}
                    </span>
                  </td>
                  <td>
                    <UiBadge tone={{ role: 'amber', publish: 'green', update: 'blue', create: 'violet', delete: 'red' }[r[3]]}>{r[1]}</UiBadge>
                  </td>
                  <td>{r[2]}</td>
                  <td className="p-muted">{r[4]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  )
}

const AI_REFRESH = 5_000 // пока в очереди есть ответы — обновляем каждые 5 секунд

function CallState({ c }) {
  if (c.call_status !== 'finished') return <UiBadge tone="neutral">Звонок идёт</UiBadge>
  if (c.pending > 0) return <UiBadge tone="amber">В очереди: {c.pending}</UiBadge>
  if (c.failed > 0 && c.failed === c.answers) return <UiBadge tone="red">Не проверен</UiBadge>
  return <UiBadge tone="green">Разбор готов</UiBadge>
}

/** ИИ-проверка звонков: сводка за сегодня и последние звонки (GET /api/panel/ai/) */
export function AiQueue() {
  useCrumbs([{ label: 'Админ-панель', to: '/admin' }, { label: 'ИИ-проверка' }])
  const { data, error, reload } = useLoad(() => panelApi.aiQueue(), [])
  const busy = data && (data.pending > 0 || data.calls.some((c) => c.call_status !== 'finished'))
  useEffect(() => {
    if (!busy) return
    const t = setInterval(reload, AI_REFRESH)
    return () => clearInterval(t)
  }, [busy, reload])

  return (
    <>
      <PageHead title="ИИ-проверка звонков" sub="Распознавание речи и разборы: что в очереди, что проверено, где ошибки">
        <Button kind="secondary" icon="repeat" onClick={reload}>
          Обновить
        </Button>
      </PageHead>
      {!data ? (
        <Loading error={error} onRetry={reload} />
      ) : (
        <>
          {data.stuck > 0 && (
            <div className="p-card" style={{ marginTop: 16, background: 'var(--amber-bg)', borderColor: 'transparent' }}>
              <b>{data.stuck} отв. ждут проверки дольше 5 минут.</b>{' '}
              <span className="t-small">Проверьте, что запущен ai-worker и у ядра и воркера одинаковый AI_INTERNAL_KEY.</span>
            </div>
          )}
          <section className="p-stats" style={{ marginTop: 16 }}>
            {[
              ['В очереди', data.pending],
              ['Проверено сегодня', data.done_today],
              ['Средняя оценка звонка', data.avg_score_today ?? '—'],
              ['Не проверено сегодня', data.failed_today],
            ].map(([a, b]) => (
              <div key={a} className="p-card p-stat">
                <span className="p-label">{a}</span>
                <b>{b}</b>
              </div>
            ))}
          </section>
          {data.avg_check_s != null && (
            <p className="t-small muted" style={{ marginTop: 8 }}>
              Ответ проверяется в среднем за {String(data.avg_check_s).replace('.', ',')} с (распознавание речи и проверка грамматики).
            </p>
          )}
          {data.grammar && (
            <p className="t-small muted" style={{ marginTop: 4 }}>
              Грамматику проверяет{' '}
              {data.grammar.local === data.grammar.checked
                ? `локальная модель ${data.grammar.model} на сервере Tildes`
                : data.grammar.local
                  ? `локальная модель (${data.grammar.local} из ${data.grammar.checked} ответов), остальные — внешняя модель`
                  : `внешняя модель ${data.grammar.model}`}
              {data.grammar.morph
                ? ` · исправления сверяет словарь apertium-kaz, сегодня отброшено ${data.grammar.dropped}`
                : ' · проверка словарём apertium-kaz не подключена'}
              .
            </p>
          )}
          <h3 className="t-h3" style={{ margin: '20px 0 10px' }}>
            Последние звонки
          </h3>
          {data.calls.length === 0 ? (
            <p className="muted">Звонков пока не было.</p>
          ) : (
            <div className="p-table-wrap">
              <table className="p-table">
                <thead>
                  <tr>
                    <th>Ученик</th>
                    <th>Урок</th>
                    <th className="hide-sm">Когда</th>
                    <th>Статус</th>
                    <th>Оценка</th>
                    <th className="hide-sm">Ответы</th>
                  </tr>
                </thead>
                <tbody>
                  {data.calls.map((c) => (
                    <tr key={c.id}>
                      <td>
                        <span className="row" style={{ gap: 10 }}>
                          <Avatar name={c.student} size={32} />
                          <b>{c.student}</b>
                        </span>
                      </td>
                      <td>
                        {c.lesson.level_code} · модуль {c.lesson.module_number} · {c.lesson.title_kz}
                      </td>
                      <td className="hide-sm muted">{formatWhen(c.started_at)}</td>
                      <td>
                        <CallState c={c} />
                        {c.failed > 0 && (
                          <div className="t-small c-red" title={c.error} style={{ marginTop: 4 }}>
                            не проверено: {c.failed} — {c.error}
                          </div>
                        )}
                      </td>
                      <td>{c.score ?? '—'}</td>
                      <td className="hide-sm">
                        {c.answers} из {c.total}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </>
  )
}
