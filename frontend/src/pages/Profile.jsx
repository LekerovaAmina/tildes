import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import Icon from '../components/Icon.jsx'
import { TopBar } from '../components/StudentLayout.jsx'
import { Avatar, Badge, Button, DemoNote, Field, Progress, Stat } from '../components/ui.jsx'
import { useAuth } from '../store/auth.jsx'
import { useContent } from '../store/content.jsx'
import { REGIONS } from '../store/demo.js'
import { rankOf, streakOf, useProgress } from '../store/progress.jsx'

// Figma «Ученик · Профиль»: личные данные (с регионом), статистика, активность, безопасность.
// Имя сохраняется на сервере; регион пока в браузере — поле region в users появится в задаче 2.

const regionKey = (uid) => `tildes-region-${uid}`

function Heat({ days }) {
  const set = new Set(days)
  const cols = []
  const d = new Date()
  d.setDate(d.getDate() - 7 * 12 + 1)
  for (let w = 0; w < 12; w++) {
    const col = []
    for (let k = 0; k < 7; k++) {
      col.push(set.has(d.toISOString().slice(0, 10)))
      d.setDate(d.getDate() + 1)
    }
    cols.push(col)
  }
  return (
    <div className="heat">
      {cols.map((c, i) => (
        <div key={i}>
          {c.map((on, j) => (
            <i key={j} className={on ? 'on' : ''} />
          ))}
        </div>
      ))}
    </div>
  )
}

export default function Profile() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const { allWords } = useContent()
  const { name, points, wordStats, activeDays, completedCardTopics, setName, reset } = useProgress()
  const rank = rankOf(points)
  const learned = useMemo(() => allWords.filter((w) => wordStats[w.id]?.learned).length, [allWords, wordStats])

  const [draft, setDraft] = useState(name)
  const [region, setRegion] = useState(() => localStorage.getItem(regionKey(user.id)) || 'Алматы')
  const [saved, setSaved] = useState(false)
  const [saving, setSaving] = useState(false)
  useEffect(() => setDraft(name), [name])

  const save = async (e) => {
    e.preventDefault()
    setSaving(true)
    try {
      if (draft.trim() !== name) await setName(draft.trim())
      try {
        localStorage.setItem(regionKey(user.id), region)
      } catch {
        /* приватный режим */
      }
      setSaved(true)
      setTimeout(() => setSaved(false), 2000)
    } finally {
      setSaving(false)
    }
  }

  const onReset = () => {
    if (window.confirm('Сбросить весь прогресс и баллы? Это нельзя отменить.')) reset()
  }
  const onLogout = async () => {
    await logout()
    navigate('/auth', { replace: true })
  }

  return (
    <>
      <TopBar title="Профиль" sub="Личные данные и статистика" />
      <div className="content">
        <div className="grow">
          <div className="ui-card row" style={{ gap: 20, flexWrap: 'wrap' }}>
            <Avatar name={name || user.name || user.email} size={72} />
            <div className="grow">
              <h2 className="t-h1">{name || user.name || 'Без имени'}</h2>
              <span className="muted">{user.email}</span>
              <div className="row" style={{ gap: 8, marginTop: 8, flexWrap: 'wrap' }}>
                <Badge tone="violet">Уровень {(user.level || 'b2').toUpperCase()}</Badge>
                <Badge tone="amber">{rank.title}</Badge>
                <Badge tone="neutral">
                  <Icon name="pin" size={12} /> {region}
                </Badge>
              </div>
            </div>
          </div>

          <form className="ui-card col" onSubmit={save}>
            <div className="card-title" style={{ marginBottom: 0 }}>
              <h3>Личные данные</h3>
              {saved && <Badge tone="green">Сохранено</Badge>}
            </div>
            <div className="form-grid">
              <Field label="Имя" icon="user" value={draft} onChange={(e) => setDraft(e.target.value)} maxLength={60} />
              <Field label="Email" icon="mail" value={user.email} disabled hint="Email нельзя изменить" />
              <Field label="Регион" icon="pin" select value={region} onChange={(e) => setRegion(e.target.value)}>
                {REGIONS.map((r) => (
                  <option key={r}>{r}</option>
                ))}
              </Field>
              <Field label="Дата регистрации" icon="calendar" value={user.date_joined ? new Date(user.date_joined).toLocaleDateString('ru') : '—'} disabled />
            </div>
            <DemoNote task="задача 2">Регион пока сохраняется только в браузере — поле появится на сервере.</DemoNote>
            <div className="player-foot">
              <Button size="m" type="submit" disabled={saving}>
                {saving ? 'Сохраняем…' : 'Сохранить'}
              </Button>
            </div>
          </form>

          <div className="ui-card col">
            <h3 className="t-h3">Безопасность</h3>
            <div className="sec-row">
              <span className="icon-box">
                <Icon name="key" size={18} />
              </span>
              <span className="grow">
                <b>Пароль</b>
                <br />
                <span className="t-small muted">Сменить через ссылку на почту</span>
              </span>
              <Button kind="secondary" to="/forgot">
                Изменить
              </Button>
            </div>
            <div className="sec-row">
              <span className="icon-box">
                <Icon name="google" size={18} />
              </span>
              <span className="grow">
                <b>Google</b>
                <br />
                <span className="t-small muted">Не подключён · появится в задаче 4</span>
              </span>
              <Button kind="secondary" disabled>
                Подключить
              </Button>
            </div>
            <div className="danger-box">
              <Icon name="trash" size={18} />
              <span className="grow">Сбросить прогресс и баллы</span>
              <Button kind="danger" onClick={onReset}>
                Сбросить
              </Button>
            </div>
            <Button kind="secondary" icon="logout" onClick={onLogout}>
              Выйти из аккаунта
            </Button>
          </div>
        </div>

        <aside className="aside">
          <div className="ui-card pad-20 col" style={{ gap: 14 }}>
            <h3 className="t-h3">Статистика</h3>
            <div className="stats-grid">
              <Stat icon="star" color="var(--gold)" value={points.toLocaleString('ru')} label="баллов" />
              <Stat icon="flame" color="var(--flame)" value={streakOf(activeDays)} label="дней подряд" />
              <Stat icon="book" color="var(--brand)" value={learned} label="слов выучено" />
              <Stat icon="check" color="var(--green)" value={completedCardTopics.length} label="тем пройдено" />
            </div>
          </div>
          <div className="ui-card pad-20 col" style={{ gap: 12 }}>
            <div className="row-between">
              <h3 className="t-h3">Ранг</h3>
              <b className="c-brand">{rank.title}</b>
            </div>
            <Progress value={rank.pct} />
            <span className="t-small muted">{rank.next ? `${rank.toNext} баллов до «${rank.next.title}» (${rank.next.ru})` : 'Высший ранг — Шешен!'}</span>
          </div>
          <div className="ui-card pad-20 col" style={{ gap: 12 }}>
            <h3 className="t-h3">Активность · 12 недель</h3>
            <Heat days={activeDays} />
          </div>
        </aside>
      </div>
    </>
  )
}
