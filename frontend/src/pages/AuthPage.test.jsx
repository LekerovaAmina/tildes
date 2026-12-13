import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import AuthPage from './AuthPage.jsx'

const auth = { status: 'guest', user: null, login: vi.fn(), register: vi.fn(), google: vi.fn() }
vi.mock('../store/auth.jsx', () => ({ useAuth: () => auth }))
vi.mock('../components/GoogleButton.jsx', () => ({ default: () => null }))

function renderAt(url = '/auth') {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <Routes>
        <Route path="/auth" element={<AuthPage />} />
        <Route path="/home" element={<p>Главная ученика</p>} />
        <Route path="/admin" element={<p>Панель учителя</p>} />
      </Routes>
    </MemoryRouter>
  )
}

describe('AuthPage: вход и регистрация', () => {
  beforeEach(() => {
    auth.status = 'guest'
  })

  it('кнопка «Войти» неактивна, пока не введены email и пароль', async () => {
    renderAt()
    const button = screen.getByRole('button', { name: 'Войти' })
    expect(button).toBeDisabled()
    await userEvent.type(screen.getByPlaceholderText('you@mail.kz'), 'kid@b.kz')
    await userEvent.type(screen.getByPlaceholderText('Ваш пароль'), 'secret-pass')
    expect(button).toBeEnabled()
  })

  it('ученик после входа попадает на главную, email без пробелов', async () => {
    auth.login.mockResolvedValue({ user: { is_staff: false } })
    renderAt()
    await userEvent.type(screen.getByPlaceholderText('you@mail.kz'), '  kid@b.kz ')
    await userEvent.type(screen.getByPlaceholderText('Ваш пароль'), 'secret-pass')
    await userEvent.click(screen.getByRole('button', { name: 'Войти' }))
    expect(auth.login).toHaveBeenCalledWith('kid@b.kz', 'secret-pass')
    expect(await screen.findByText('Главная ученика')).toBeInTheDocument()
  })

  it('учитель после входа попадает в панель', async () => {
    auth.login.mockResolvedValue({ user: { is_staff: true } })
    renderAt()
    await userEvent.type(screen.getByPlaceholderText('you@mail.kz'), 't@b.kz')
    await userEvent.type(screen.getByPlaceholderText('Ваш пароль'), 'secret-pass')
    await userEvent.click(screen.getByRole('button', { name: 'Войти' }))
    expect(await screen.findByText('Панель учителя')).toBeInTheDocument()
  })

  it('неверный пароль — текст ошибки от сервера, остаёмся на странице', async () => {
    auth.login.mockRejectedValue(Object.assign(new Error('401'), { status: 401, data: { detail: 'Неверный email или пароль' } }))
    renderAt()
    await userEvent.type(screen.getByPlaceholderText('you@mail.kz'), 'kid@b.kz')
    await userEvent.type(screen.getByPlaceholderText('Ваш пароль'), 'wrong')
    await userEvent.click(screen.getByRole('button', { name: 'Войти' }))
    expect(await screen.findByText('Неверный email или пароль')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Вход в Tildes' })).toBeInTheDocument()
  })

  it('регистрация не уходит на сервер с коротким паролем', async () => {
    renderAt('/auth?mode=register')
    await userEvent.type(screen.getByPlaceholderText('you@mail.kz'), 'new@b.kz')
    await userEvent.type(screen.getByPlaceholderText('Минимум 8 символов'), 'short')
    await userEvent.click(screen.getByRole('button', { name: 'Создать аккаунт' }))
    expect(screen.getByText('Пароль — минимум 8 символов')).toBeInTheDocument()
    expect(auth.register).not.toHaveBeenCalled()
  })

  it('уже вошедшего сразу отправляет дальше', () => {
    auth.status = 'user'
    auth.user = { is_staff: false }
    renderAt()
    expect(screen.getByText('Главная ученика')).toBeInTheDocument()
  })
})
