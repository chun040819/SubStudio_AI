import { Sparkles } from 'lucide-react'
import { Diagnostic } from '@/components/Diagnostic'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from '@/components/ui/dialog'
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
      <div className="rounded-md bg-muted p-2 text-sm">
        <p className="text-muted-foreground mb-1 text-xs">{t('Original')}</p>
        <p className="whitespace-pre-wrap break-words">
          {prefix}<del className="bg-destructive/15 text-destructive">{removed}</del>{suffix}
        </p>
      </div>
      <div className="rounded-md bg-muted p-2 text-sm">
        <p className="text-muted-foreground mb-1 text-xs">{t('Suggested')}</p>
        <p className="whitespace-pre-wrap break-words">
          {text ? <>{prefix}<ins className="bg-success/15 font-medium text-success no-underline">{added}</ins>{suffix}</> : t('Remove all text')}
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
      <Button size="sm" variant="ghost" disabled={locked || !canPolish} onClick={() => void polish()}>
        <Sparkles />{t('AI Polish')}
      </Button>
      {entries.length > 0 && (
        <Dialog>
          <DialogTrigger asChild>
            <Button size="sm" variant="secondary" disabled={locked}>
              {t('Review ({count})', { count: entries.length })}
            </Button>
          </DialogTrigger>
          <DialogContent className="sm:max-w-2xl">
            <DialogHeader>
              <DialogTitle>{t('AI Polish suggestions')}</DialogTitle>
              <DialogDescription>{t('AI suggests easier-to-read wording. Accept the changes you like or revert them.')}</DialogDescription>
            </DialogHeader>
            {error && <Diagnostic detail={error} />}
            <ul className="-mx-1 max-h-[60dvh] divide-y overflow-y-auto px-1">
              {entries.map(({ cue, suggestion }) => (
                <li key={cue.id} className="defer-row space-y-2 py-3">
                  <Badge variant="outline" className="tabular-nums">{formatDuration(cue.start)}</Badge>
                  <CueDiff original={suggestion.original} text={suggestion.text} />
                  <div className="flex justify-end gap-2">
                    <Button size="sm" variant="ghost" disabled={locked} onClick={() => void review('revert', { [cue.id]: suggestion })}>
                      {t('Revert')}
                    </Button>
                    <Button size="sm" variant="outline" disabled={locked} onClick={() => void review('accept', { [cue.id]: suggestion })}>
                      {t('Accept')}
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
            <DialogFooter>
              <DialogClose asChild><Button variant="outline">{t('Close')}</Button></DialogClose>
              <Button
                disabled={locked || entries.length === 0}
                onClick={() => void review('accept', Object.fromEntries(entries.map(({ cue, suggestion }) => [cue.id, suggestion])))}
              >
                {t('Accept all')}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </>
  )
}
