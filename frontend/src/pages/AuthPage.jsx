import { useState } from 'react'
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { errorText } from '../api/client.js'
import Icon from '../components/Icon.jsx'
import { Logo } from '../components/StudentLayout.jsx'
import { Button, Field } from '../components/ui.jsx'
import { useAuth } from '../store/auth.jsx'

// Figma «Вход» / «Регистрация»: слева фиолетовая бренд-панель, справа форма.
// Вход через Google — пока демо (задача 4 в плане: django-allauth).

export function AuthShell({ children, head = 'Казахский язык — каждый день понемногу', sub }) {
  return (
    <div className="auth">
      <aside className="auth-brand">
        <span className="logo">
          <span className="logo-mark">Т</span>
          <span>
            <b>Tildes</b>
            <small>Қазақ тілі</small>
          </span>
        </span>
        <div className="auth-head">{head}</div>
        <p className="auth-sub">{sub || 'Уроки по шагам: слова, грамматика, карточки, текст, тест и звонок с персонажем, который разбирает вашу речь.'}</p>
        <ul className="auth-feats">
          {['Путь по модулям учебника B2', 'Карточки с интервальным повторением', 'Голосовые звонки и разбор ошибок', 'Баллы, ранги и рейтинг'].map((t) => (
            <li key={t}>
              <span className="auth-check">
                <Icon name="check" size={16} />
              </span>
              {t}
            </li>
          ))}
        </ul>
        <div className="auth-letters">Ә Ғ Қ Ң Ө Ұ Ү Һ І</div>
      </aside>
      <main className="auth-main">
        <div className="auth-form">
          <div className="auth-mobile-logo">
            <Logo />
          </div>
          {children}
        </div>
      </main>
    </div>
  )
}

function strength(pw) {
  let s = 0
  if (pw.length >= 8) s++
  if (/[A-ZА-ЯӘҒҚҢӨҰҮҺІ]/.test(pw) && /[a-zа-яәғқңөұүһі]/.test(pw)) s++
  if (/\d/.test(pw)) s++
  if (/[^\w\s]/.test(pw) || pw.length >= 12) s++
  return s
}

export default function AuthPage() {
  const [params] = useSearchParams()
  const isRegister = params.get('mode') === 'register'
  const { status, user, login, register } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()

  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [show, setShow] = useState(false)
  const [agree, setAgree] = useState(true)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [googleNote, setGoogleNote] = useState(false)

  const after = (u) => {
    const from = location.state?.from
    if (u.is_staff) return from?.startsWith('/admin') ? from : '/admin'
    return from && from !== '/' ? from : '/home'
  }

  if (status === 'user') return <Navigate to={after(user)} replace />

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    if (isRegister && password.length < 8) return setError('Пароль — минимум 8 символов')
    setBusy(true)
    try {
      const res = isRegister ? await register(email.trim(), password, name.trim()) : await login(email.trim(), password)
      navigate(after(res.user), { replace: true })
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  const s = strength(password)

  return (
    <AuthShell>
      <div className="col" style={{ gap: 8 }}>
        <h1>{isRegister ? 'Создать аккаунт' : 'Вход в Tildes'}</h1>
        <p className="muted">{isRegister ? 'Начните с уровня B2 — первые уроки уже ждут.' : 'Рады видеть снова! Продолжим с того места, где вы остановились.'}</p>
      </div>

      <Button kind="google" size="l" block type="button" onClick={() => setGoogleNote(true)}>
        {isRegister ? 'Регистрация через Google' : 'Войти через Google'}
      </Button>
      {googleNote && (
        <div className="demo-note">
          <span className="demo-tag">Демо</span>
          <span>
            Вход через Google появится после подключения OAuth на сервере. <span className="demo-task">План: задача 4</span>
          </span>
        </div>
      )}
      <div className="auth-divider">или по email</div>

      <form className="col" onSubmit={submit} noValidate>
        {isRegister && <Field label="Имя" icon="user" placeholder="Как к вам обращаться" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" />}
        <Field label="Email" icon="mail" type="email" placeholder="you@mail.kz" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" required />
        <Field
          label="Пароль"
          icon="lock"
          type={show ? 'text' : 'password'}
          placeholder={isRegister ? 'Минимум 8 символов' : 'Ваш пароль'}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete={isRegister ? 'new-password' : 'current-password'}
          error={error && !isRegister ? ' ' : undefined}
          right={
            <button type="button" className="link" onClick={() => setShow((v) => !v)} aria-label={show ? 'Скрыть пароль' : 'Показать пароль'} style={{ color: 'var(--ink-400)' }}>
              <Icon name={show ? 'eyeOff' : 'eye'} size={18} />
            </button>
          }
        />
        {isRegister && password && (
          <div className="col" style={{ gap: 6 }}>
            <div className={`pw-meter ${s <= 1 ? 'weak' : s === 2 ? 'mid' : ''}`}>
              {[0, 1, 2, 3].map((i) => (
                <i key={i} className={i < s ? 'on' : ''} />
              ))}
            </div>
            <span className="t-small muted">{['Слабый пароль', 'Слабый пароль', 'Средний пароль', 'Надёжный пароль', 'Очень надёжный пароль'][s]}</span>
          </div>
        )}
        {!isRegister && (
          <div className="row-between">
            <label className="checkbox">
              <input type="checkbox" defaultChecked /> Запомнить меня
            </label>
            <Link to="/forgot" className="link">
              Забыли пароль?
            </Link>
          </div>
        )}
        {isRegister && (
          <label className="checkbox t-small">
            <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} /> Соглашаюсь с правилами и обработкой данных
          </label>
        )}
        {error && <p className="error-text">{error}</p>}
        <Button size="l" block type="submit" disabled={busy || !email || !password || (isRegister && !agree)}>
          {busy ? 'Подождите…' : isRegister ? 'Создать аккаунт' : 'Войти'}
        </Button>
      </form>

      <p className="muted" style={{ textAlign: 'center' }}>
        {isRegister ? 'Уже есть аккаунт? ' : 'Нет аккаунта? '}
        <Link className="link" to={isRegister ? '/auth' : '/auth?mode=register'}>
          {isRegister ? 'Войти' : 'Зарегистрироваться'}
        </Link>
      </p>
    </AuthShell>
  )
}
