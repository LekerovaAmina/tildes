import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, errorText } from '../api/client.js'
import Icon from '../components/Icon.jsx'
import { TopBar } from '../components/StudentLayout.jsx'
import { Avatar, Badge, Button, Field, Progress, Stat } from '../components/ui.jsx'
import { useAuth } from '../store/auth.jsx'
import { useContent } from '../store/content.jsx'
import { rankOf, streakOf, useProgress } from '../store/progress.jsx'
import { REGION_OPTIONS, regionLabel } from '../store/regions.js'

// Figma «Ученик · Профиль»: личные данные (имя, уровень, регион), статистика, активность, безопасность.
// Сохранение — PATCH /api/me/ (backend/learning/auth.py).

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
  const { user, logout, setUser } = useAuth()
  const navigate = useNavigate()
  const { allWords, levels } = useContent()
  const { name, points, wordStats, activeDays, completedCardTopics, applyProfile, reset } = useProgress()
  const rank = rankOf(points)
  const learned = useMemo(() => allWords.filter((w) => wordStats[w.id]?.learned).length, [allWords, wordStats])

  const [draft, setDraft] = useState(name)
  const [region, setRegion] = useState(user.region || '')
  const [level, setLevel] = useState((user.level || 'B2').toUpperCase())
  const [saved, setSaved] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => setDraft(name), [name])
  // Выбрать можно только опубликованные уровни (и текущий, даже если он скрыт)
  const levelOptions = levels.filter((l) => l.available || l.id.toUpperCase() === level)

  const save = async (e) => {
    e.preventDefault()
    setSaving(true)
    setError('')
    try {
      const { user: fresh } = await api.updateMe({ name: draft.trim(), level, region })
      setUser(fresh)
      applyProfile({ name: fresh.name, level: fresh.level })
      setSaved(true)
      setTimeout(() => setSaved(false), 2000)
    } catch (err) {
      setError(errorText(err))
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
                {user.region && (
                  <Badge tone="neutral">
                    <Icon name="pin" size={12} /> {user.region_label || regionLabel(user.region)}
                  </Badge>
                )}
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
              <Field label="Уровень" icon="layers" select value={level} onChange={(e) => setLevel(e.target.value)}>
                {levelOptions.length === 0 && <option value={level}>{level}</option>}
                {levelOptions.map((l) => (
                  <option key={l.id} value={l.id.toUpperCase()}>
                    {l.id.toUpperCase()} · {l.ru}
                  </option>
                ))}
              </Field>
              <Field label="Регион" icon="pin" select value={region} onChange={(e) => setRegion(e.target.value)}>
                <option value="">Не указан</option>
                {REGION_OPTIONS.map((r) => (
                  <option key={r.code} value={r.code}>
                    {r.label}
                  </option>
                ))}
              </Field>
              <Field label="Дата регистрации" icon="calendar" value={user.date_joined ? new Date(user.date_joined).toLocaleDateString('ru') : '—'} disabled />
            </div>
            {error && <p className="error-text">{error}</p>}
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
                <span className="t-small muted">Можно входить через Google с тем же email — {user.email}</span>
              </span>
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
