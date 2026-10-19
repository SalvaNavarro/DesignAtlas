import { useEffect, useState } from 'react'
import { handleInternalNavigation } from './navigation'
import { Header } from './components/Header'
import { HomePage } from './pages/HomePage'
import { LoaderPage } from './pages/LoaderPage'
import { PreviewPage } from './pages/PreviewPage'
import { TaskDetailPage } from './pages/TaskDetailPage'
import './App.css'

type Route =
  | { name: 'home' }
  | { name: 'loader' }
  | { name: 'preview' }
  | { name: 'task-detail'; projectId: string; taskNo: number }
  | { name: 'not-found' }

function App() {
  const [route, setRoute] = useState(() => getRoute(window.location.pathname))

  useEffect(() => {
    const handleLocationChange = () => setRoute(getRoute(window.location.pathname))

    window.addEventListener('popstate', handleLocationChange)
    return () => window.removeEventListener('popstate', handleLocationChange)
  }, [])

  if (route.name === 'home') {
    return <HomePage />
  }

  if (route.name === 'task-detail') {
    return <TaskDetailPage projectId={route.projectId} taskNo={route.taskNo} />
  }

  if (route.name === 'loader') {
    return <LoaderPage />
  }

  if (route.name === 'preview') {
    return <PreviewPage />
  }

  return (
    <main className="app-not-found">
      <Header />
      <h1>Page not found</h1>
      <a href="/" onClick={handleInternalNavigation('/')}>
        Back to tasks
      </a>
    </main>
  )
}

function getRoute(pathname: string): Route {
  if (pathname === '/') {
    return { name: 'home' }
  }

  if (pathname === '/loader') {
    return { name: 'loader' }
  }

  if (pathname === '/preview') {
    return { name: 'preview' }
  }

  const match = /^\/tasks\/([^/]+)\/(\d+)$/.exec(pathname)

  if (match) {
    return {
      name: 'task-detail',
      projectId: decodeURIComponent(match[1]),
      taskNo: Number(match[2]),
    }
  }

  return { name: 'not-found' }
}

export default App

