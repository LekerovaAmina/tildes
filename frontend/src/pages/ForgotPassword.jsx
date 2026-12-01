import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import Icon from '../components/Icon.jsx'
import { Button, DemoNote, Field } from '../components/ui.jsx'
import { AuthShell } from './AuthPage.jsx'

// Figma «Забыли пароль» (2 состояния) и «Новый пароль».
// API восстановления пароля ещё нет — задача 3 в плане (POST /api/auth/password/forgot/ и /reset/).

export function ForgotPassword() {
  const [email, setEmail] = useState('')
  const [sent, setSent] = useState(false)

  if (sent) {
    return (
      <AuthShell head="Проверьте почту">
        <span className="auth-icon green">
          <Icon name="mail" size={28} />
        </span>
        <div className="col" style={{ gap: 8 }}>
          <h1>Письмо отправлено</h1>
          <p className="muted">
            Мы отправили ссылку для сброса пароля на <b style={{ color: 'var(--ink-900)' }}>{email}</b>. Ссылка действует 1 час.
          </p>
        </div>
        <div className="info-note">
          <Icon name="question" size={18} />
          <span>Не пришло письмо? Проверьте папку «Спам» или отправьте ещё раз через минуту.</span>
        </div>
        <Button size="l" block to="/reset?token=demo">
          Открыть ссылку из письма
        </Button>
        <Button kind="secondary" size="l" block onClick={() => setSent(false)}>
          Отправить ещё раз
        </Button>
        <DemoNote task="задача 3">Письмо не отправляется — кнопка выше открывает экран нового пароля.</DemoNote>
        <Link to="/auth" className="auth-back">
          <Icon name="arrow-left" size={16} /> Вернуться ко входу
        </Link>
      </AuthShell>
    )
  }

  return (
    <AuthShell head="Восстановим доступ">
      <Link to="/auth" className="auth-back">
        <Icon name="arrow-left" size={16} /> Назад
      </Link>
      <span className="auth-icon">
        <Icon name="key" size={28} />
      </span>
      <div className="col" style={{ gap: 8 }}>
        <h1>Забыли пароль?</h1>
        <p className="muted">Введите email, который указывали при регистрации. Мы пришлём ссылку для создания нового пароля.</p>
      </div>
      <form
        className="col"
        onSubmit={(e) => {
          e.preventDefault()
          if (email.includes('@')) setSent(true)
        }}
      >
        <Field label="Email" icon="mail" type="email" placeholder="you@mail.kz" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
        <Button size="l" block type="submit" disabled={!email.includes('@')}>
          Отправить ссылку
        </Button>
      </form>
      <DemoNote task="задача 3">Восстановление пароля пока не подключено к серверу.</DemoNote>
    </AuthShell>
  )
}

export function ResetPassword() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const [pw, setPw] = useState('')
  const [pw2, setPw2] = useState('')
  const [done, setDone] = useState(false)
  const mismatch = pw2 && pw !== pw2

  if (done) {
    return (
      <AuthShell head="Готово!">
        <span className="auth-icon green">
          <Icon name="check" size={28} />
        </span>
        <h1>Пароль изменён</h1>
        <p className="muted">Теперь войдите с новым паролем.</p>
        <Button size="l" block onClick={() => navigate('/auth')}>
          Войти
        </Button>
      </AuthShell>
    )
  }

  return (
    <AuthShell head="Новый пароль">
      <span className="auth-icon">
        <Icon name="lock" size={28} />
      </span>
      <div className="col" style={{ gap: 8 }}>
        <h1>Придумайте новый пароль</h1>
        <p className="muted">Минимум 8 символов. Лучше — с цифрами и заглавными буквами.</p>
      </div>
      <form
        className="col"
        onSubmit={(e) => {
          e.preventDefault()
          if (pw.length >= 8 && !mismatch) setDone(true)
        }}
      >
        <Field label="Новый пароль" icon="lock" type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" hint={pw && pw.length < 8 ? 'Минимум 8 символов' : undefined} />
        <Field label="Повторите пароль" icon="lock" type="password" value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" error={mismatch ? 'Пароли не совпадают' : undefined} />
        <Button size="l" block type="submit" disabled={pw.length < 8 || pw !== pw2}>
          Сохранить пароль
        </Button>
      </form>
      {params.get('token') === 'demo' && <DemoNote task="задача 3">Пароль не меняется на сервере — это демонстрация экрана.</DemoNote>}
    </AuthShell>
  )
}
