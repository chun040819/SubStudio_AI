import { lazy, Suspense, useEffect, useState } from 'react'
import { api } from '@/api'
import { JobStatus } from '@/components/JobStatus'
import { HealthBanner } from '@/components/HealthBanner'
import { Home } from '@/components/Home'
import { Spinner } from '@/components/ui/spinner'
import { TooltipProvider } from '@/components/ui/tooltip'
import { useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

// The editor is most of the bundle; Home loads without it and fetches it while the user picks a video.
const loadWorkspace = () => import('@/components/Workspace')
const Workspace = lazy(() => loadWorkspace().then((module) => ({ default: module.Workspace })))

function Loading() {
  const { t } = useI18n()
  return (
    <div role="status" className="text-muted-foreground flex flex-1 items-center justify-center gap-2 text-sm">
      <Spinner />
      {t('Loading…')}
    </div>
  )
}

export default function App() {
  const current = useStore((s) => s.current)
  const checkHealth = useStore((s) => s.checkHealth)
  const loadStyles = useStore((s) => s.loadStyles)

  const [activity, setActivity] = useState<Awaited<ReturnType<typeof api.activeJob>>>(null)

  useEffect(() => {
    let stopped = false
    let timer: number
    let last: Awaited<ReturnType<typeof api.activeJob>> = null
    const poll = async () => {
      try {
        const active = await api.activeJob()
        if (active) last = active
        else if (last && (last.job.status === 'running' || last.job.status === 'pausing')) {
          const job = await api.readJob(last.job.id).catch(() => null)
          last = job ? { ...last, job } : null
        }
        // Each poll parses a fresh object. Keep the old one when nothing changed, so App and the
        // whole Workspace below it do not re-render every second while a Job runs.
        const next = last
        if (!stopped) setActivity((shown) => JSON.stringify(shown) === JSON.stringify(next) ? shown : next)
      } finally {
        if (!stopped) timer = window.setTimeout(() => { void poll().catch(() => undefined) }, 1000)
      }
    }
    void poll().catch(() => undefined)
    return () => {
      stopped = true
      window.clearTimeout(timer)
    }
  }, [])

  useEffect(() => {
    const idle = window.requestIdleCallback?.(() => void loadWorkspace()) ?? window.setTimeout(() => void loadWorkspace(), 1500)
    return () => {
      if (window.cancelIdleCallback) window.cancelIdleCallback(idle)
      else window.clearTimeout(idle)
    }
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
    <TooltipProvider delayDuration={300}>
      <div className="flex h-dvh flex-col">
        <HealthBanner />
        {activity && activity.projectId !== current?.id && (
          <JobStatus job={activity.job} cueCount={0} global />
        )}
        {current ? (
          <Suspense fallback={<Loading />}>
            <Workspace key={current.id} project={current} />
          </Suspense>
        ) : <Home />}
      </div>
    </TooltipProvider>
  )
}
