import { Diagnostic } from '@/components/Diagnostic'
import { Card } from '@/components/ui/card'
import { useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

export function HealthBanner() {
  const { t } = useI18n()
  const health = useStore((s) => s.health)
  if (!health || (health.ffmpeg.ok && health.apiKey.ok)) return null

  return (
    <Card role="alert" className="m-2 gap-2 p-3 text-sm">
      <p className="text-destructive font-medium">{t('Setup problem')}</p>
      <div className="space-y-2">
        {!health.ffmpeg.ok && (
          <Diagnostic detail={health.ffmpeg.message} fallback="Check the FFmpeg installation and subtitle support." announce={false} />
        )}
        {!health.apiKey.ok && (
          <Diagnostic detail={health.apiKey.message} fallback="Check the iAI API key configuration." announce={false} />
        )}
      </div>
    </Card>
  )
}
