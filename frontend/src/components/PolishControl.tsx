import { useRef } from 'react'
import type { Project } from '@/api'
import { Button } from '@/components/ui/button'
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

function CueDiff({ original, text }: { original: string; text: string }) {
  const { prefix, removed, added, suffix } = cueDiff(original, text)
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      <div className="rounded bg-muted p-2 text-sm">
        <p className="text-muted-foreground mb-1 text-xs">Original</p>
        <p className="whitespace-pre-wrap break-words">
          {prefix}<del className="text-destructive">{removed}</del>{suffix}
        </p>
      </div>
      <div className="rounded bg-muted p-2 text-sm">
        <p className="text-muted-foreground mb-1 text-xs">Suggested</p>
        <p className="whitespace-pre-wrap break-words">
          {text ? <>{prefix}<ins className="font-medium">{added}</ins>{suffix}</> : 'Remove all text'}
        </p>
      </div>
    </div>
  )
}

export function PolishControl({ project, locked }: { project: Project; locked: boolean }) {
  const dialog = useRef<HTMLDialogElement>(null)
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
      <Button variant="outline" disabled={locked || !canPolish} onClick={() => void polish()}>
        AI Polish
      </Button>
      {entries.length > 0 && (
        <Button variant="outline" disabled={locked} onClick={() => dialog.current?.showModal()}>
          Review ({entries.length})
        </Button>
      )}
      <dialog
        ref={dialog}
        aria-labelledby="polish-review-title"
        className="bg-popover text-popover-foreground m-auto w-[min(42rem,calc(100%-2rem))] max-h-[85vh] overflow-auto rounded-lg border p-5"
      >
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <h2 id="polish-review-title" className="font-medium">AI Polish suggestions</h2>
          <Button
            disabled={locked || entries.length === 0}
            onClick={() => void review('accept', Object.fromEntries(entries.map(({ cue, suggestion }) => [cue.id, suggestion])))}
          >
            Accept all
          </Button>
        </div>
        {error && <p role="alert" className="text-destructive mb-3 text-sm">{error}</p>}
        {entries.length === 0 && <p role="status" className="text-muted-foreground text-sm">No suggestions to review.</p>}
        <ul className="divide-y">
          {entries.map(({ cue, suggestion }) => (
            <li key={cue.id} className="space-y-2 py-3">
              <p className="text-muted-foreground text-xs tabular-nums">{formatDuration(cue.start)}</p>
              <CueDiff original={suggestion.original} text={suggestion.text} />
              <div className="flex justify-end gap-2">
                <Button size="sm" variant="ghost" disabled={locked} onClick={() => void review('revert', { [cue.id]: suggestion })}>
                  Revert
                </Button>
                <Button size="sm" variant="outline" disabled={locked} onClick={() => void review('accept', { [cue.id]: suggestion })}>
                  Accept
                </Button>
              </div>
            </li>
          ))}
        </ul>
        <form method="dialog" className="mt-4 flex justify-end">
          <Button variant="ghost">Close</Button>
        </form>
      </dialog>
    </>
  )
}
