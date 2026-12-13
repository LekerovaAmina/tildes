import { useEffect } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import RequireAuth from './components/RequireAuth.jsx'
import StudentLayout from './components/StudentLayout.jsx'
import AuthPage from './pages/AuthPage.jsx'
import { ForgotPassword, ResetPassword } from './pages/ForgotPassword.jsx'
import Home from './pages/Home.jsx'
import Lesson from './pages/Lesson.jsx'
import LessonStep from './pages/LessonStep.jsx'
import ReviewRoute from './pages/CardSession.jsx'
import { CallPage, CallReport, CallsPage } from './pages/Call.jsx'
import Profile from './pages/Profile.jsx'
import Rating from './pages/Rating.jsx'
import PanelLayout from './panel/PanelLayout.jsx'
import Dashboard from './panel/pages/Dashboard.jsx'
import Levels from './panel/pages/Levels.jsx'
import LessonBuilder from './panel/pages/LessonBuilder.jsx'
import CardsEditor from './panel/pages/CardsEditor.jsx'
import GrammarEditor from './panel/pages/GrammarEditor.jsx'
import TextQuizEditor from './panel/pages/TextQuizEditor.jsx'
import Placeholder from './panel/pages/Placeholder.jsx'
import ScenarioEditor, { ScenarioList } from './panel/pages/ScenarioEditor.jsx'
import { AiQueue, Audit, Online, Users } from './panel/pages/People.jsx'

// Маршруты UI v2 (Figma «Tildes — UI/UX v2»).

function ScrollToTop() {
  const { pathname, hash } = useLocation()
  useEffect(() => {
    if (!hash) window.scrollTo(0, 0)
  }, [pathname, hash])
  return null
}

export default function App() {
  return (
    <>
      <ScrollToTop />
      <Routes>
        {/* Вход, регистрация, восстановление пароля */}
        <Route path="/auth" element={<AuthPage />} />
        <Route path="/login" element={<Navigate to="/auth" replace />} />
        <Route path="/register" element={<Navigate to="/auth?mode=register" replace />} />
        <Route path="/forgot" element={<ForgotPassword />} />
        <Route path="/reset" element={<ResetPassword />} />

        {/* Админ-панель и кабинет учителя — только admin / teacher; «Пользователи», «Онлайн», «Журнал» — только admin (PanelLayout) */}
        <Route path="/admin" element={<PanelLayout />}>
          <Route index element={<Dashboard />} />
          <Route path="online" element={<Online />} />
          <Route path="users" element={<Users />} />
          <Route path="audit" element={<Audit />} />
          <Route path="scenarios" element={<ScenarioList />} />
          <Route path="ai" element={<AiQueue />} />
          <Route path="levels" element={<Levels />} />
          <Route path="levels/:code" element={<Levels />} />
          <Route path="lessons/:id" element={<LessonBuilder />} />
          <Route path="lessons/:id/cards" element={<CardsEditor />} />
          <Route path="lessons/:id/grammar" element={<GrammarEditor />} />
          <Route path="lessons/:id/text" element={<TextQuizEditor />} />
          <Route path="lessons/:id/scenario" element={<ScenarioEditor />} />
          <Route path="listening" element={<Placeholder section="listening" />} />
          <Route path="speaking" element={<Placeholder section="speaking" />} />
          <Route path="writing" element={<Placeholder section="writing" />} />
        </Route>
        <Route path="/panel/*" element={<Navigate to="/admin" replace />} />

        {/* Ученик */}
        <Route element={<RequireAuth />}>
          {/* Шаги урока — в «плеере» без меню */}
          <Route path="/lessons/:id/step/:step" element={<LessonStep />} />
          <Route path="/lessons/:id/call" element={<CallPage />} />
          <Route path="/lessons/:id/call/report" element={<CallReport />} />
          <Route path="/review" element={<ReviewRoute />} />
          <Route element={<StudentLayout />}>
            <Route path="/home" element={<Home />} />
            <Route path="/lessons/:id" element={<Lesson />} />
            <Route path="/calls" element={<CallsPage />} />
            <Route path="/rating" element={<Rating />} />
            <Route path="/profile" element={<Profile />} />
          </Route>
          {/* старые адреса */}
          <Route path="/cards/*" element={<Navigate to="/review" replace />} />
          <Route path="/topics/*" element={<Navigate to="/home" replace />} />
        </Route>
        <Route path="/" element={<Navigate to="/home" replace />} />
        <Route path="*" element={<Navigate to="/home" replace />} />
      </Routes>
    </>
  )
}
