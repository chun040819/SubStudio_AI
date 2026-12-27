import { lazy, Suspense, useEffect, useState } from 'react'
import { api } from '@/api'
import { HealthBanner } from '@/components/HealthBanner'
import { Home } from '@/components/Home'
import { JobStatus } from '@/components/JobStatus'
import { useI18n } from '@/lib/i18n'
import { connectRoute, useRoute } from '@/lib/route'
import { useStore } from '@/store'

// The editor is most of the bundle; Home fetches it while the user picks a video.
const loadWorkspace = () => import('@/components/Workspace')
const Workspace = lazy(() => loadWorkspace().then((module) => ({ default: module.Workspace })))

const BUSY_POLL_MS = 1000
const IDLE_POLL_MS = 5000

function Loading() {
  const { t } = useI18n()
  return <p role="status" className="text-muted-foreground m-auto">{t('Loading…')}</p>
}

/** A Job of another Project, shown above whatever is open. */
function BackgroundJob() {
  const currentId = useStore((s) => s.current?.id)
  const [activity, setActivity] = useState<Awaited<ReturnType<typeof api.activeJob>>>(null)

  // Restarts when a Project opens or closes, so its running Job shows at once.
  useEffect(() => {
    let stopped = false
    let timer: number
    let last: Awaited<ReturnType<typeof api.activeJob>> = null
    const poll = async () => {
      let active: typeof last = null
      try {
        // A tab nobody sees does not need fresh progress.
        if (document.hidden) return
        active = await api.activeJob()
        if (active) last = active
        else if (last && (last.job.status === 'running' || last.job.status === 'pausing')) {
          const job = await api.readJob(last.job.id).catch(() => null)
          last = job ? { ...last, job } : null
        }
        // Each poll parses a fresh object; keep the old one when nothing changed.
        const next = last
        if (!stopped) setActivity((shown) => JSON.stringify(shown) === JSON.stringify(next) ? shown : next)
      } catch {
        // The next poll tries again.
      } finally {
        if (!stopped) timer = window.setTimeout(() => void poll(), active ? BUSY_POLL_MS : IDLE_POLL_MS)
      }
    }
    void poll()
    return () => {
      stopped = true
      window.clearTimeout(timer)
    }
  }, [currentId])

  if (!activity || activity.projectId === currentId) return null
  return <JobStatus job={activity.job} cueCount={0} global />
}

export default function App() {
  const current = useStore((s) => s.current)
  const checkHealth = useStore((s) => s.checkHealth)
  const loadStyles = useStore((s) => s.loadStyles)
  const { projectId } = useRoute()

  useEffect(() => connectRoute(), [])

  useEffect(() => {
    // Safari has no requestIdleCallback.
    const timer = window.setTimeout(() => void loadWorkspace(), 1000)
    return () => window.clearTimeout(timer)
  }, [])

  useEffect(() => {
    void checkHealth()
    void loadStyles()
  }, [checkHealth, loadStyles])

  // A file dropped outside the drop zone must not navigate away from the app.
  useEffect(() => {
    const ignore = (event: DragEvent) => event.preventDefault()
    window.addEventListener('dragover', ignore)
    window.addEventListener('drop', ignore)
    return () => {
      window.removeEventListener('dragover', ignore)
      window.removeEventListener('drop', ignore)
    }
  }, [])

  return (
    <div className="ap-shell">
      <HealthBanner />
      <BackgroundJob />
      {current
        ? <Suspense fallback={<Loading />}><Workspace key={current.id} project={current} /></Suspense>
        // An address that names a Project opens it without flashing the list first.
        : projectId ? <Loading /> : <Home />}
    </div>
  )
}
