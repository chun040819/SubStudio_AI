import { Diagnostic } from '@/components/Diagnostic'
import { GlassCard } from '@/components/liquid-glass/glass-card'
import { useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

export function HealthBanner() {
  const { t } = useI18n()
  const health = useStore((s) => s.health)
  if (!health || (health.ffmpeg.ok && health.apiKey.ok)) return null

  return (
    <GlassCard role="alert" tint={0.9} className="m-2 space-y-2 p-3 text-sm">
      <p className="text-destructive font-medium">{t('Setup problem')}</p>
      <div className="space-y-2">
        {!health.ffmpeg.ok && (
          <Diagnostic detail={health.ffmpeg.message} fallback="Check the FFmpeg installation and subtitle support." announce={false} />
        )}
        {!health.apiKey.ok && (
          <Diagnostic detail={health.apiKey.message} fallback="Check the iAI API key configuration." announce={false} />
        )}
      </div>
    </GlassCard>
  )
}
