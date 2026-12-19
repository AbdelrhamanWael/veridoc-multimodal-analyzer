import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes } from 'react-router'
import { AppShell } from '@/components/app/AppShell'
import { CardSkeleton } from '@/components/app/common'
import Overview from '@/pages/Overview'
import Documents from '@/pages/Documents'
import Recent from '@/pages/Recent'

// heavy pages (PDF.js, charts) are split out of the entry bundle
const Workspace = lazy(() => import('@/pages/Workspace'))
const Assistant = lazy(() => import('@/pages/Assistant'))
const AnalyticsPage = lazy(() => import('@/pages/Analytics'))
const SettingsPage = lazy(() => import('@/pages/Settings'))

const fallback = <div className="grid gap-4 p-6 md:grid-cols-2"><CardSkeleton /><CardSkeleton /></div>

export default function App() {
  return (
    <Suspense fallback={fallback}>
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<Overview />} />
          <Route path="documents" element={<Documents />} />
          <Route path="documents/:id" element={<Workspace />} />
          <Route path="recent" element={<Recent />} />
          <Route path="assistant" element={<Assistant />} />
          <Route path="assistant/:id" element={<Assistant />} />
          <Route path="analytics" element={<AnalyticsPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </Suspense>
  )
}
