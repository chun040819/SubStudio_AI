import { useEffect } from 'react'
import { HealthBanner } from '@/components/HealthBanner'
import { Home } from '@/components/Home'
import { Workspace } from '@/components/Workspace'
import { useStore } from '@/store'

export default function App() {
  const current = useStore((s) => s.current)
  const checkHealth = useStore((s) => s.checkHealth)
  const loadStyles = useStore((s) => s.loadStyles)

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
    <div className="flex h-dvh flex-col">
      <HealthBanner />
      {current ? <Workspace key={current.id} project={current} /> : <Home />}
    </div>
  )
}
