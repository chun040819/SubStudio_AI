import { TriangleAlert } from 'lucide-react'

import { Diagnostic } from '@/components/Diagnostic'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

export function HealthBanner() {
  const { t } = useI18n()
  const health = useStore((s) => s.health)
  if (!health || (health.ffmpeg.ok && health.apiKey.ok)) return null

  return (
    <Alert variant="destructive" className="rounded-none border-x-0 border-t-0">
      <TriangleAlert />
      <AlertTitle>{t('Setup problem')}</AlertTitle>
      <AlertDescription className="grid gap-2">
        {!health.ffmpeg.ok && (
          <Diagnostic detail={health.ffmpeg.message} fallback="Check the FFmpeg installation and subtitle support." announce={false} />
        )}
        {!health.apiKey.ok && (
          <Diagnostic detail={health.apiKey.message} fallback="Check the iAI API key configuration." announce={false} />
        )}
      </AlertDescription>
    </Alert>
  )
}
