import { Diagnostic } from '@/components/Diagnostic'
import { GlassButton } from '@/components/liquid-glass/glass-button'
import { GlassDialog, GlassDialogClose, GlassDialogContent, GlassDialogFooter, GlassDialogTitle, GlassDialogTrigger } from '@/components/liquid-glass/glass-dialog'
import { useI18n } from '@/lib/i18n'
import type { Project } from '@/api'
import { formatDuration } from '@/lib/format'
import { useStore } from '@/store'

function cueDiff(original: string, suggested: string) {
  const before = Array.from(original)
  const after = Array.from(suggested)
  const length = Math.min(before.length, after.length)
  let prefix = 0
  let suffix = 0
  while (prefix < length && before[prefix] === after[prefix]) prefix++
  while (suffix < length - prefix && before.at(-1 - suffix) === after.at(-1 - suffix)) suffix++

  return {
    prefix: before.slice(0, prefix).join(''),
    removed: before.slice(prefix, before.length - suffix).join(''),
    added: after.slice(prefix, after.length - suffix).join(''),
    suffix: before.slice(before.length - suffix).join(''),
  }
}

export function CueDiff({ original, text }: { original: string; text: string }) {
  const { t } = useI18n()
  const { prefix, removed, added, suffix } = cueDiff(original, text)
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      <div className="rounded bg-muted p-2 text-sm">
        <p className="text-muted-foreground mb-1 text-xs">{t('Original')}</p>
        <p className="whitespace-pre-wrap break-words">
          {prefix}<del className="text-destructive">{removed}</del>{suffix}
        </p>
      </div>
      <div className="rounded bg-muted p-2 text-sm">
        <p className="text-muted-foreground mb-1 text-xs">{t('Suggested')}</p>
        <p className="whitespace-pre-wrap break-words">
          {text ? <>{prefix}<ins className="font-medium">{added}</ins>{suffix}</> : t('Remove all text')}
        </p>
      </div>
    </div>
  )
}

export function PolishControl({ project, locked }: { project: Project; locked: boolean }) {
  const { t } = useI18n()
  const polish = useStore((s) => s.polish)
  const review = useStore((s) => s.reviewPolish)
  const error = useStore((s) => s.error)
  const entries = (project.cues ?? []).flatMap((cue) => {
    const suggestion = project.polishSuggestions?.[cue.id]
    return suggestion?.original === cue.text ? [{ cue, suggestion }] : []
  })
  const canPolish = project.cues?.some((cue) => cue.text.trim()) ?? false

  return (
    <>
      <GlassButton size="sm" material="tinted" disabled={locked || !canPolish} onClick={() => void polish()}>
        {t('AI Polish')}
      </GlassButton>
      <GlassDialog>
        {entries.length > 0 && (
          <GlassDialogTrigger asChild disabled={locked}>
            <GlassButton size="sm" material="tinted" disabled={locked}>
              {t('Review ({count})', { count: entries.length })}
            </GlassButton>
          </GlassDialogTrigger>
        )}
        <GlassDialogContent className="w-[min(42rem,calc(100%-2rem))]! max-h-[85dvh] overflow-auto">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <GlassDialogTitle>{t('AI Polish suggestions')}</GlassDialogTitle>
            <GlassButton material="tinted" className="bg-neutral-900 text-white dark:bg-white dark:text-neutral-900"
              disabled={locked || entries.length === 0}
              onClick={() => void review('accept', Object.fromEntries(entries.map(({ cue, suggestion }) => [cue.id, suggestion])))}
            >
              {t('Accept all')}
            </GlassButton>
          </div>
          {error && <Diagnostic detail={error} />}
          {entries.length === 0 && <p role="status" className="text-muted-foreground text-sm">{t('No suggestions to review.')}</p>}
          <ul className="divide-y">
            {entries.map(({ cue, suggestion }) => (
              <li key={cue.id} className="space-y-2 py-3">
                <p className="text-muted-foreground text-xs tabular-nums">{formatDuration(cue.start)}</p>
                <CueDiff original={suggestion.original} text={suggestion.text} />
                <div className="flex justify-end gap-2">
                  <GlassButton size="sm" disabled={locked} onClick={() => void review('revert', { [cue.id]: suggestion })}>
                    {t('Revert')}
                  </GlassButton>
                  <GlassButton size="sm" disabled={locked} onClick={() => void review('accept', { [cue.id]: suggestion })}>
                    {t('Accept')}
                  </GlassButton>
                </div>
              </li>
            ))}
          </ul>
          <GlassDialogFooter>
            <GlassDialogClose>{t('Close')}</GlassDialogClose>
          </GlassDialogFooter>
        </GlassDialogContent>
      </GlassDialog>
    </>
  )
}
