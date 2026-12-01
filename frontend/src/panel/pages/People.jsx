import { useMemo, useState } from 'react'
import Icon from '../../components/Icon.jsx'
import { Avatar, Badge as UiBadge, Button, DemoNote, Field, RoleBadge } from '../../components/ui.jsx'
import { DEMO_USERS, REGIONS } from '../../store/demo.js'
import { Modal, PageHead, useCrumbs } from '../ui.jsx'

// Figma «Админ · Пользователи», «Карточка пользователя», «Смена роли», «Онлайн», «Журнал действий».
// API для этих экранов ещё нет (задачи 9, 11 и 21 в плане) — данные демонстрационные.

const ROLES = [
  { id: 'student', title: 'Ученик', text: 'Проходит уроки, видит свой прогресс и рейтинг' },
  { id: 'teacher', title: 'Учитель', text: 'Создаёт уроки и сценарии звонков, смотрит прогресс учеников' },
  { id: 'admin', title: 'Админ', text: 'Всё, что учитель, плюс пользователи, роли и журнал' },
]
const roleTitle = (r) => ROLES.find((x) => x.id === r)?.title || r

function Drawer({ user, onClose, onRole }) {
  const [role, setRole] = useState(user.role)
  const [confirm, setConfirm] = useState(false)
  return (
    <>
      <div className="p-side-backdrop" style={{ display: 'block', zIndex: 60 }} onClick={onClose} />
      <aside className="drawer">
        <div className="row-between">
          <h2 className="t-h2">Пользователь</h2>
          <button className="icon-btn" onClick={onClose} aria-label="Закрыть">
            <Icon name="x" size={18} />
          </button>
        </div>
        <div className="row" style={{ gap: 16 }}>
          <Avatar name={user.name} size={64} />
          <div className="grow">
            <b className="t-h3">{user.name}</b>
            <div className="muted">{user.email}</div>
            <div className="row" style={{ gap: 8, marginTop: 6 }}>
              <RoleBadge role={user.role} />
              {user.online ? <UiBadge tone="green">онлайн</UiBadge> : <UiBadge tone="neutral">был(а) {user.seen}</UiBadge>}
            </div>
          </div>
        </div>
        <div className="stats-grid">
          <div className="ui-stat">
            <b>{user.level}</b>
            <span>уровень</span>
          </div>
          <div className="ui-stat">
            <b>{user.points.toLocaleString('ru')}</b>
            <span>баллов</span>
          </div>
          <div className="ui-stat">
            <b>{user.region}</b>
            <span>регион</span>
          </div>
          <div className="ui-stat">
            <b>{user.joined}</b>
            <span>регистрация</span>
          </div>
        </div>
        {user.where && (
          <div className="info-note">
            <Icon name="eye" size={18} /> Сейчас: {user.where}
          </div>
        )}
        <div className="col" style={{ gap: 8 }}>
          <b>Роль</b>
          {ROLES.map((r) => (
            <label key={r.id} className={`role-opt ${role === r.id ? 'on' : ''}`}>
              <input type="radio" name="role" checked={role === r.id} onChange={() => setRole(r.id)} />
              <span>
                <b>{r.title}</b>
                <br />
                <span className="t-small muted">{r.text}</span>
              </span>
            </label>
          ))}
        </div>
        <Button size="l" block disabled={role === user.role} onClick={() => setConfirm(true)}>
          Сменить роль
        </Button>
        <Button kind="secondary" size="l" block icon="key">
          Сбросить пароль
        </Button>
      </aside>
      {confirm && (
        <Modal
          title="Сменить роль?"
          sub={`${user.name}: ${roleTitle(user.role)} → ${roleTitle(role)}`}
          onClose={() => setConfirm(false)}
          footer={
            <>
              <Button kind="secondary" onClick={() => setConfirm(false)}>
                Отмена
              </Button>
              <Button
                onClick={() => {
                  onRole(user.id, role)
                  setConfirm(false)
                }}
              >
                Подтвердить
              </Button>
            </>
          }
        >
          <div className="demo-note" style={{ margin: '0 0 8px' }}>
            <span>
              {role === 'student'
                ? 'Пользователь потеряет доступ к админ-панели.'
                : role === 'admin'
                  ? 'Админ может менять роли других и видеть журнал действий.'
                  : 'Учитель сможет создавать и публиковать уроки.'}{' '}
              Действие запишется в журнал.
            </span>
          </div>
        </Modal>
      )}
    </>
  )
}

export function Users() {
  useCrumbs([{ label: 'Админ-панель', to: '/admin' }, { label: 'Пользователи' }])
  const [users, setUsers] = useState(DEMO_USERS)
  const [q, setQ] = useState('')
  const [role, setRole] = useState('')
  const [region, setRegion] = useState('')
  const [sel, setSel] = useState(null)

  const list = useMemo(
    () =>
      users.filter(
        (u) =>
          (!q || `${u.name} ${u.email}`.toLowerCase().includes(q.toLowerCase())) && (!role || u.role === role) && (!region || u.region === region)
      ),
    [users, q, role, region]
  )
  const selected = users.find((u) => u.id === sel)

  return (
    <>
      <PageHead title="Пользователи" sub={`${users.length} аккаунтов · ${users.filter((u) => u.online).length} онлайн`}>
        <Button kind="secondary" icon="upload">
          Экспорт CSV
        </Button>
      </PageHead>
      <DemoNote task="задача 9">Список демонстрационный: API /api/panel/users/ появится на сервере.</DemoNote>
      <section className="p-card" style={{ marginTop: 16 }}>
        <div className="filters">
          <Field icon="search" placeholder="Имя или email" value={q} onChange={(e) => setQ(e.target.value)} />
          <Field select value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="">Все роли</option>
            {ROLES.map((r) => (
              <option key={r.id} value={r.id}>
                {r.title}
              </option>
            ))}
          </Field>
          <Field select value={region} onChange={(e) => setRegion(e.target.value)}>
            <option value="">Все регионы</option>
            {REGIONS.map((r) => (
              <option key={r}>{r}</option>
            ))}
          </Field>
        </div>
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
                        <br />
                        <span className="t-small muted">{u.email}</span>
                      </span>
                    </span>
                  </td>
                  <td>
                    <RoleBadge role={u.role} />
                  </td>
                  <td className="hide-sm">{u.level}</td>
                  <td className="hide-sm muted">{u.region}</td>
                  <td>
                    <b>{u.points.toLocaleString('ru')}</b>
                  </td>
                  <td className="hide-sm muted">{u.online ? <span className="c-green">онлайн</span> : u.seen}</td>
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
        </div>
      </section>
      {selected && <Drawer key={selected.id + selected.role} user={selected} onClose={() => setSel(null)} onRole={(id, r) => setUsers((us) => us.map((u) => (u.id === id ? { ...u, role: r } : u)))} />}
    </>
  )
}

export function OnlineList({ compact }) {
  const online = DEMO_USERS.filter((u) => u.online)
  return (
    <div className="col" style={{ gap: 4 }}>
      {online.map((u) => (
        <div key={u.id} className="lb-row">
          <span style={{ position: 'relative' }}>
            <Avatar name={u.name} size={32} />
            <i className="online-dot" />
          </span>
          <span className="grow">
            <b>{u.name}</b>
            {!compact && <RoleBadge role={u.role} />}
            <br />
            <span className="t-small muted">{u.where}</span>
          </span>
          <span className="t-small muted">{u.seen}</span>
        </div>
      ))}
    </div>
  )
}

export function Online() {
  useCrumbs([{ label: 'Админ-панель', to: '/admin' }, { label: 'Онлайн' }])
  return (
    <>
      <PageHead title="Онлайн сейчас" sub="Кто на сайте за последние 5 минут и чем занят" />
      <DemoNote task="задача 11">Данные демонстрационные: last_seen и «где сейчас» начнёт отдавать сервер.</DemoNote>
      <div className="p-grid-2-1" style={{ marginTop: 16 }}>
        <section className="p-card">
          <h2>5 человек онлайн</h2>
          <OnlineList />
        </section>
        <section className="p-card">
          <h2>По разделам</h2>
          {[
            ['Карточки', 2],
            ['Звонок', 1],
            ['Тест', 1],
            ['Конструктор', 1],
          ].map(([a, b]) => (
            <div key={a} className="row-between">
              <span>{a}</span>
              <b>{b}</b>
            </div>
          ))}
        </section>
      </div>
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

export function Scenarios() {
  useCrumbs([{ label: 'Админ-панель', to: '/admin' }, { label: 'Сценарии звонков' }])
  const [items, setItems] = useState([
    { type: 'read_aloud', kz: 'Менің атым Айгүл.', ru: 'Меня зовут Айгүл.' },
    { type: 'question', kz: 'Сіздің көңіл-күйіңізді не көтереді?', ru: 'Что поднимает вам настроение?' },
    { type: 'read_aloud', kz: 'Қуанышты күн!', ru: 'Радостный день!' },
    { type: 'question', kz: 'Ренжіген досыңызға не айтасыз?', ru: 'Что вы скажете обиженному другу?' },
    { type: 'question', kz: 'Сіз үшін бақыт деген не?', ru: 'Что для вас счастье?' },
  ])
  const upd = (i, k, v) => setItems((it) => it.map((x, j) => (j === i ? { ...x, [k]: v } : x)))
  return (
    <>
      <PageHead title="Сценарий звонка · урок 1.1" sub="5 реплик персонажа: прочитать вслух или ответить на вопрос">
        <Button kind="secondary" icon="eye">
          Предпросмотр
        </Button>
        <Button icon="check">Опубликовать</Button>
      </PageHead>
      <DemoNote task="задача 18">Редактор работает в браузере; сохранение в таблицу call_scenarios появится на сервере.</DemoNote>
      <div className="p-grid-2-1" style={{ marginTop: 16 }}>
        <section className="p-card">
          {items.map((it, i) => (
            <div key={i} className="scenario-row">
              <span className="q-num">{i + 1}</span>
              <div className="grow col" style={{ gap: 8 }}>
                <div className="row" style={{ gap: 8 }}>
                  <Field select value={it.type} onChange={(e) => upd(i, 'type', e.target.value)}>
                    <option value="read_aloud">Прочитать вслух</option>
                    <option value="question">Вопрос</option>
                  </Field>
                </div>
                <Field label="По-казахски" value={it.kz} onChange={(e) => upd(i, 'kz', e.target.value)} />
                <Field label="Перевод" value={it.ru} onChange={(e) => upd(i, 'ru', e.target.value)} />
              </div>
              <button className="icon-btn" aria-label="Удалить" onClick={() => setItems((x) => x.filter((_, j) => j !== i))}>
                <Icon name="trash" size={16} />
              </button>
            </div>
          ))}
          <Button kind="ghost" icon="plus" onClick={() => setItems((x) => [...x, { type: 'question', kz: '', ru: '' }])}>
            Добавить реплику
          </Button>
        </section>
        <section className="p-card">
          <h2>Персонаж</h2>
          <div className="row" style={{ gap: 12 }}>
            <span className="char-ring" style={{ width: 64, height: 64 }}>
              <span style={{ width: 52, height: 52, fontSize: 20 }}>Ә</span>
            </span>
            <span>
              <b>Әсем</b>
              <br />
              <span className="t-small muted">имя и голос уточняются</span>
            </span>
          </div>
          <p className="p-muted">Порядок реплик — как в списке. Ученик отвечает голосом, ИИ проверяет ответ после звонка.</p>
        </section>
      </div>
    </>
  )
}

export function AiQueue() {
  useCrumbs([{ label: 'Админ-панель', to: '/admin' }, { label: 'ИИ-проверка' }])
  return (
    <>
      <PageHead title="ИИ-проверка звонков" sub="Очередь распознавания речи и разборов" />
      <DemoNote task="задачи 19–20">Появится, когда на сервере заработают распознавание речи (Whisper) и разбор ответов (LLM).</DemoNote>
      <section className="p-stats" style={{ marginTop: 16 }}>
        {[
          ['В очереди', '0'],
          ['Обработано сегодня', '—'],
          ['Средняя оценка', '—'],
          ['Ошибки', '0'],
        ].map(([a, b]) => (
          <div key={a} className="p-card p-stat">
            <span className="p-label">{a}</span>
            <b>{b}</b>
          </div>
        ))}
      </section>
    </>
  )
}
