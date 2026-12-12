import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, errorText } from '../api/client.js'
import Icon from '../components/Icon.jsx'
import { TopBar } from '../components/StudentLayout.jsx'
import { Avatar, Button, Spinner } from '../components/ui.jsx'
import { useAuth } from '../store/auth.jsx'
import { RANKS, rankOf, useProgress } from '../store/progress.jsx'
import { regionLabel } from '../store/regions.js'

// Figma «Ученик · Рейтинг»: пьедестал, таблица, внизу строка «Вы — N-й».
// Данные — GET /api/leaderboard/?region=&limit=100 → { top, me }. Упрощение к демо: без вкладки «Эта неделя».

const TABS = [
  ['all', 'Всё время'],
  ['region', 'Мой регион'],
]

export default function Rating() {
  const { points, name } = useProgress()
  const { user } = useAuth()
  const myRegion = user.region || ''
  const [tab, setTab] = useState('all')
  const [board, setBoard] = useState(null)
  const [error, setError] = useState(null)
  const needRegion = tab === 'region' && !myRegion

  useEffect(() => {
    if (needRegion) return
    let alive = true
    setBoard(null)
    setError(null)
    api
      .leaderboard({ region: tab === 'region' ? myRegion : '' })
      .then((b) => alive && setBoard(b))
      .catch((e) => alive && setError(e))
    return () => {
      alive = false
    }
  }, [tab, myRegion, needRegion, points, name])

  const top = board?.top || []
  const me = board?.me
  const podium = [top[1], top[0], top[2]].filter(Boolean)
  const where = tab === 'region' ? ` · ${user.region_label || regionLabel(myRegion)}` : ''

  return (
    <>
      <TopBar title="Рейтинг" sub={`Ученики с наибольшим числом баллов${where}`}>
        <div className="seg">
          {TABS.map(([k, t]) => (
            <button key={k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>
              {t}
            </button>
          ))}
        </div>
      </TopBar>
      <div className="content">
        <div className="grow">
          {needRegion ? (
            <div className="ui-card result-card">
              <div style={{ fontSize: 48 }}>📍</div>
              <h2 className="t-h2">Регион не указан</h2>
              <p className="muted">Выберите регион в профиле — и здесь появится рейтинг учеников вашего региона.</p>
              <Button size="l" to="/profile">
                Открыть профиль
              </Button>
            </div>
          ) : error ? (
            <div className="ui-card result-card">
              <h2 className="t-h2">Не удалось загрузить рейтинг</h2>
              <p className="muted">{errorText(error)}</p>
            </div>
          ) : !board ? (
            <Spinner />
          ) : top.length === 0 ? (
            <p className="muted">Пока никого нет — станьте первым!</p>
          ) : (
            <>
              <div className="podium">
                {podium.map((u) => (
                  <div key={u.place} className={u.place === 1 ? 'first' : ''} style={{ minHeight: u.place === 1 ? 220 : 180 }}>
                    <span style={{ fontSize: 28 }}>{['🥇', '🥈', '🥉'][u.place - 1]}</span>
                    <Avatar name={u.name} size={u.place === 1 ? 64 : 48} />
                    <b>{u.me ? 'Вы' : u.name}</b>
                    <span className="muted t-small">{u.points.toLocaleString('ru')} баллов</span>
                  </div>
                ))}
              </div>
              <div className="ui-card pad-0 table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th style={{ width: 60 }}>#</th>
                      <th>Ученик</th>
                      <th className="hide-sm">Ранг</th>
                      {tab === 'all' && <th className="hide-sm">Регион</th>}
                      <th className="num">Баллы</th>
                    </tr>
                  </thead>
                  <tbody>
                    {top.map((u) => (
                      <tr key={u.place} className={u.me ? 'sel' : ''}>
                        <td>
                          <b className={u.place <= 3 ? 'c-flame' : 'muted'}>{u.place}</b>
                        </td>
                        <td>
                          <span className="row" style={{ gap: 10 }}>
                            <Avatar name={u.name} size={32} />
                            <b>{u.me ? `${u.name} (вы)` : u.name}</b>
                          </span>
                        </td>
                        <td className="hide-sm muted">{rankOf(u.points).title}</td>
                        {tab === 'all' && <td className="hide-sm muted">{u.region_label || '—'}</td>}
                        <td className="num">{u.points.toLocaleString('ru')}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {board.total > top.length && (
                <p className="t-small muted">
                  Показаны первые {top.length} из {board.total}
                </p>
              )}
            </>
          )}
          {board && !needRegion && !error && <MyPlace me={me} total={board.total} region={tab === 'region'} />}
        </div>
        <aside className="aside">
          <div className="ui-card pad-20 col" style={{ gap: 10 }}>
            <h3 className="t-h3">Ранги</h3>
            {RANKS.map((r) => (
              <div key={r.title} className="row-between" style={{ fontWeight: rankOf(points).title === r.title ? 700 : 500 }}>
                <span className="row" style={{ gap: 8 }}>
                  {rankOf(points).title === r.title && <Icon name="star" size={16} className="c-gold" />}
                  {r.title} <span className="muted t-small">· {r.ru}</span>
                </span>
                <span className="muted">{r.min}+</span>
              </div>
            ))}
          </div>
          <div className="ui-card pad-20 col" style={{ gap: 10 }}>
            <h3 className="t-h3">Как получить баллы</h3>
            {[
              ['«Я выучил» на карточке', '+10'],
              ['«Учить ещё раз»', '+2'],
              ['Тема карточек впервые', '+30'],
              ['Повторение темы', '+10'],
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

/** Строка внизу: «Вы — N-й» (место приходит с сервера, даже если вы не в топ-100) */
function MyPlace({ me, total, region }) {
  const { user } = useAuth()
  if (!me) {
    return (
      <div className="my-place is-out">
        <Icon name="star" size={20} className="c-gold" />
        <span className="grow t-small">
          {user.role !== 'student' ? 'Учителя и админы в рейтинге не участвуют.' : 'Наберите баллы в уроках — и вы появитесь в рейтинге.'}
        </span>
        {region && <Link to="/profile" className="link t-small">Регион в профиле</Link>}
      </div>
    )
  }
  return (
    <div className="my-place">
      <b className="c-brand t-h2">Вы — {me.place}-й</b>
      <span className="grow">
        <span className="t-small muted">
          из {total} · {rankOf(me.points).title}
        </span>
      </span>
      <b>{me.points.toLocaleString('ru')} баллов</b>
    </div>
  )
}
