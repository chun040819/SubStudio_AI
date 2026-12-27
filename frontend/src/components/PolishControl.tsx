import { ListChecks, WandSparkles } from 'lucide-react'
import { Diagnostic } from '@/components/Diagnostic'
import { AppButton } from '@/components/AppButton'
import { AppDialog, AppDialogBar, AppDialogContent, AppDialogTrigger } from '@/components/AppDialog'
import { ToolRow } from '@/components/ToolRow'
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
      <div className="ap-box text-sm">
        <p className="text-muted-foreground mb-1 text-xs">{t('Original')}</p>
        <p className="whitespace-pre-wrap break-words">
          {prefix}<del className="text-destructive">{removed}</del>{suffix}
        </p>
      </div>
      <div className="ap-box text-sm">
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
      <ToolRow icon={<WandSparkles className="ap-icon" />} title={t('AI Polish')} detail={t('Suggest easier-to-read wording to review')}
        chevron={false} disabled={locked || !canPolish} onClick={() => void polish()} />
      <AppDialog>
        {entries.length > 0 && (
          <AppDialogTrigger>
            <ToolRow icon={<ListChecks className="ap-icon" />} title={t('AI Polish suggestions')} value={entries.length} disabled={locked} />
          </AppDialogTrigger>
        )}
        <AppDialogContent wide>
          <AppDialogBar title={t('AI Polish suggestions')} dismiss={t('Close')} action={
            <AppButton variant="primary" disabled={locked || entries.length === 0}
              onClick={() => void review('accept', Object.fromEntries(entries.map(({ cue, suggestion }) => [cue.id, suggestion])))}
            >
              {t('Accept all')}
            </AppButton>
          } />
          {error && <Diagnostic detail={error} />}
          {entries.length === 0 && <p role="status" className="text-muted-foreground text-sm">{t('No suggestions to review.')}</p>}
          <ul className="ap-group divide-y empty:hidden">
            {entries.map(({ cue, suggestion }) => (
              <li key={cue.id} className="space-y-2 p-4">
                <p className="text-muted-foreground text-xs tabular-nums">{formatDuration(cue.start)}</p>
                <CueDiff original={suggestion.original} text={suggestion.text} />
                <div className="flex justify-end gap-2">
                  <AppButton disabled={locked} onClick={() => void review('revert', { [cue.id]: suggestion })}>
                    {t('Revert')}
                  </AppButton>
                  <AppButton disabled={locked} onClick={() => void review('accept', { [cue.id]: suggestion })}>
                    {t('Accept')}
                  </AppButton>
                </div>
              </li>
            ))}
          </ul>
        </AppDialogContent>
      </AppDialog>
    </>
  )
}
