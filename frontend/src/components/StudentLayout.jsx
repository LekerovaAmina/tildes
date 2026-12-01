import { useEffect } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useAuth } from '../store/auth.jsx'
import { rankOf, streakOf, useProgress } from '../store/progress.jsx'
import Icon from './Icon.jsx'
import { Avatar, Progress } from './ui.jsx'

// Каркас ученика (Figma «Ученик · …»): меню 264px на десктопе,
// рельс 80px на планшете, нижний таббар на телефоне.

export const NAV = [
  { to: '/home', icon: 'map', label: 'Главная', short: 'Путь' },
  { to: '/review', icon: 'cards', label: 'Повторение', short: 'Слова' },
  { to: '/calls', icon: 'phone', label: 'Звонки', short: 'Звонки' },
  { to: '/rating', icon: 'trophy', label: 'Рейтинг', short: 'Рейтинг' },
  { to: '/profile', icon: 'user', label: 'Профиль', short: 'Профиль' },
]

export function Logo({ small }) {
  return (
    <span className="logo">
      <span className="logo-mark">Т</span>
      {!small && (
        <span>
          <b>Tildes</b>
          <small>Қазақ тілі</small>
        </span>
      )}
    </span>
  )
}

export default function StudentLayout() {
  const { user } = useAuth()
  const { points, level, setLevel } = useProgress()
  const rank = rankOf(points)
  // Пока открыт только B2 — новому ученику ставим его сразу (экран выбора уровня убран)
  useEffect(() => {
    if (!level) setLevel('b2')
  }, [level, setLevel])

  return (
    <div className="shell">
      <aside className="side">
        <NavLink to="/home">
          <Logo />
        </NavLink>
        <div className="side-section">Обучение</div>
        {NAV.map((n) => (
          <NavLink key={n.to} to={n.to} className="nav-item">
            <Icon name={n.icon} size={20} /> {n.label}
          </NavLink>
        ))}
        {user?.is_staff && (
          <>
            <div className="side-section">Команда</div>
            <NavLink to="/admin" className="nav-item">
              <Icon name="shield" size={20} /> Админ-панель
            </NavLink>
          </>
        )}
        <div className="side-spacer" />
        <div className="level-card">
          <div className="row-between">
            <b>Уровень {(level || 'b2').toUpperCase()}</b>
            <span className="level-code">{rank.title}</span>
          </div>
          <Progress value={rank.pct} />
          <span className="t-small muted">{rank.next ? `${rank.toNext} баллов до «${rank.next.title}»` : 'Высший ранг'}</span>
        </div>
      </aside>

      <nav className="rail" aria-label="Меню">
        <span className="logo-mark">Т</span>
        {NAV.map((n) => (
          <NavLink key={n.to} to={n.to} className="rail-item">
            <Icon name={n.icon} size={22} />
            {n.short}
          </NavLink>
        ))}
        {user?.is_staff && (
          <NavLink to="/admin" className="rail-item">
            <Icon name="shield" size={22} />
            Админ
          </NavLink>
        )}
      </nav>

      <div className="main">
        <Outlet />
      </div>

      <nav className="tabbar" aria-label="Меню">
        {NAV.map((n) => (
          <NavLink key={n.to} to={n.to} className="tab-item">
            <Icon name={n.icon} size={22} />
            {n.short}
          </NavLink>
        ))}
      </nav>
    </div>
  )
}

/** Верхняя панель страницы: заголовок, подзаголовок, серия, баллы, аватар */
export function TopBar({ title, sub, back, children }) {
  const navigate = useNavigate()
  const { user } = useAuth()
  const { points, activeDays, name } = useProgress()
  const streak = streakOf(activeDays)
  return (
    <header className="topbar">
      {back && (
        <button className="icon-btn" onClick={() => navigate(back)} aria-label="Назад">
          <Icon name="arrow-left" size={20} />
        </button>
      )}
      <div className="topbar-titles">
        <h1>{title}</h1>
        {sub && <p>{sub}</p>}
      </div>
      {children}
      <span className="chip hide-mobile" title="Дней подряд">
        <Icon name="flame" size={18} className="c-flame" /> {streak}
      </span>
      <span className="chip" title="Баллы">
        <Icon name="star" size={18} className="c-gold" /> {points.toLocaleString('ru')}
      </span>
      <NavLink to="/profile" className="hide-mobile" aria-label="Профиль">
        <Avatar name={name || user?.name || user?.email} size={40} />
      </NavLink>
    </header>
  )
}
