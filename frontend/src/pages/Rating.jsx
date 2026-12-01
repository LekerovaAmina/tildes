import { useEffect, useState } from 'react'
import { api } from '../api/client.js'
import Icon from '../components/Icon.jsx'
import { TopBar } from '../components/StudentLayout.jsx'
import { Avatar, DemoNote, Spinner } from '../components/ui.jsx'
import { RANKS, rankOf, useProgress } from '../store/progress.jsx'

// Figma «Ученик · Рейтинг»: пьедестал, таблица, своё место. Данные — GET /api/leaderboard/.
// Фильтры «Неделя / По региону» — после задачи 2 (регион) и истории баллов.

export default function Rating() {
  const { points, name } = useProgress()
  const [board, setBoard] = useState(null)
  const [error, setError] = useState(false)
  const [tab, setTab] = useState('all')

  useEffect(() => {
    api
      .leaderboard()
      .then((b) => {
        setBoard(b)
        setError(false)
      })
      .catch(() => setError(true))
  }, [points, name])

  const me = board?.find((u) => u.me)
  const top = board?.slice(0, 3) || []
  const order = [top[1], top[0], top[2]].filter(Boolean)

  return (
    <>
      <TopBar title="Рейтинг" sub="Ученики с наибольшим числом баллов">
        <div className="seg hide-mobile">
          {[
            ['all', 'Всё время'],
            ['week', 'Неделя'],
            ['region', 'Мой регион'],
          ].map(([k, t]) => (
            <button key={k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>
              {t}
            </button>
          ))}
        </div>
      </TopBar>
      <div className="content">
        <div className="grow">
          {tab !== 'all' && <DemoNote task="задача 2">Фильтры по неделе и региону появятся на сервере — пока показан общий рейтинг.</DemoNote>}
          {error && <p className="error-text">Не удалось загрузить рейтинг.</p>}
          {!board && !error && <Spinner />}
          {board && board.length > 0 && (
            <>
              <div className="podium">
                {order.map((u) => (
                  <div key={u.place} className={u.place === 1 ? 'first' : ''} style={{ minHeight: u.place === 1 ? 220 : 180 }}>
                    <span style={{ fontSize: 28 }}>{['🥇', '🥈', '🥉'][u.place - 1]}</span>
                    <Avatar name={u.name} size={u.place === 1 ? 64 : 48} />
                    <b>{u.me ? 'Вы' : u.name}</b>
                    <span className="muted t-small">{u.points.toLocaleString('ru')} баллов</span>
                  </div>
                ))}
              </div>
              {me && (
                <div className="my-place">
                  <b className="c-brand t-h2">#{me.place}</b>
                  <span className="grow">
                    <b>Ваше место</b>
                    <br />
                    <span className="t-small muted">{rankOf(me.points).title}</span>
                  </span>
                  <b>{me.points.toLocaleString('ru')}</b>
                </div>
              )}
              <div className="ui-card pad-0 table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th style={{ width: 60 }}>#</th>
                      <th>Ученик</th>
                      <th className="hide-sm">Ранг</th>
                      <th className="num">Баллы</th>
                    </tr>
                  </thead>
                  <tbody>
                    {board.map((u) => (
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
                        <td className="num">{u.points.toLocaleString('ru')}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
          {board && board.length === 0 && <p className="muted">Пока никого нет — станьте первым!</p>}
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
              ['Звонок', '+20'],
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
