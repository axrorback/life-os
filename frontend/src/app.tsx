import { Suspense, lazy } from 'react'
import { Navigate, Route, Routes } from 'react-router'
import { Toaster } from 'sonner'
import { Failure, Skeleton } from './components/layout'
import { Shell } from './components/shell'
import { UserProvider, useMe, useSession } from './lib/session'
import { useTheme } from './lib/theme'
import { LoginPage } from './pages/login'

const page = <Name extends string>(load: () => Promise<Record<Name, () => React.JSX.Element>>, name: Name) =>
  lazy(() => load().then((module) => ({ default: module[name] })))

const Overview = page(() => import('./pages/overview'), 'OverviewPage')
const Activity = page(() => import('./pages/activity'), 'ActivityPage')
const Projects = page(() => import('./pages/projects'), 'ProjectsPage')
const Project = page(() => import('./pages/project'), 'ProjectPage')
const Tasks = page(() => import('./pages/tasks'), 'TasksPage')
const GitHub = page(() => import('./pages/github'), 'GitHubPage')
const Habits = page(() => import('./pages/habits'), 'HabitsPage')
const Prayers = page(() => import('./pages/prayers'), 'PrayersPage')
const Planning = page(() => import('./pages/planning'), 'PlanningPage')
const Reports = page(() => import('./pages/reports'), 'ReportsPage')
const Files = page(() => import('./pages/files'), 'FilesPage')
const Integrations = page(() => import('./pages/integrations'), 'IntegrationsPage')
const OAuthCallback = page(() => import('./pages/oauth-callback'), 'OAuthCallbackPage')
const Settings = page(() => import('./pages/settings'), 'SettingsPage')

function SignedIn() {
  const me = useMe()
  if (me.error) return <div className="mx-auto max-w-lg p-8"><Failure error={me.error} retry={() => me.refetch()} /></div>
  if (!me.data) return <div className="p-8"><Skeleton className="h-40" /></div>
  return (
    <UserProvider value={me.data}>
      <Shell>
        <Suspense fallback={<div className="p-8"><Skeleton className="h-64" /></div>}>
          <Routes>
            <Route index element={<Overview />} />
            <Route path="planning" element={<Planning />} />
            <Route path="tasks" element={<Tasks />} />
            <Route path="habits" element={<Habits />} />
            <Route path="prayers" element={<Prayers />} />
            <Route path="projects" element={<Projects />} />
            <Route path="projects/:id" element={<Project />} />
            <Route path="github" element={<GitHub />} />
            <Route path="activity" element={<Activity />} />
            <Route path="reports" element={<Reports />} />
            <Route path="files" element={<Files />} />
            <Route path="integrations" element={<Integrations />} />
            <Route path="integrations/callback/:provider" element={<OAuthCallback />} />
            <Route path="settings/:tab?" element={<Settings />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Suspense>
      </Shell>
    </UserProvider>
  )
}

export function App() {
  const { status } = useSession()
  const { resolved } = useTheme()
  return (
    <>
      {status === 'loading' && <div className="p-8"><Skeleton className="h-40" /></div>}
      {status === 'signed-out' && <LoginPage />}
      {status === 'signed-in' && <SignedIn />}
      <Toaster theme={resolved} position="bottom-right" />
    </>
  )
}
