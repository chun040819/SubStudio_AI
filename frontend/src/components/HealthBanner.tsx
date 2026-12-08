import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { useStore } from '@/store'

export function HealthBanner() {
  const health = useStore((s) => s.health)
  const problems = health ? [health.ffmpeg, health.apiKey].filter((check) => !check.ok) : []
  if (problems.length === 0) return null

  return (
    <Alert variant="destructive" className="rounded-none border-x-0 border-t-0">
      <AlertTitle>Setup problem</AlertTitle>
      <AlertDescription>
        {problems.map((check) => (
          <p key={check.message}>{check.message}</p>
        ))}
      </AlertDescription>
    </Alert>
  )
}
