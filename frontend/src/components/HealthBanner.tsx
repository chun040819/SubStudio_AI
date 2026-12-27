import { Diagnostic } from '@/components/Diagnostic'
import { useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

export function HealthBanner() {
  const { t } = useI18n()
  const health = useStore((s) => s.health)
  if (!health || (health.ffmpeg.ok && health.apiKey.ok)) return null

  return (
    <div role="alert" className="flex flex-wrap items-start gap-x-4 gap-y-1 bg-card px-4 py-2 text-sm">
      <p className="text-destructive font-semibold">{t('Setup problem')}</p>
      {!health.ffmpeg.ok && (
        <Diagnostic detail={health.ffmpeg.message} fallback="Check the FFmpeg installation and subtitle support." announce={false} />
      )}
      {!health.apiKey.ok && (
        <Diagnostic detail={health.apiKey.message} fallback="Check the iAI API key configuration." announce={false} />
      )}
    </div>
  )
}
