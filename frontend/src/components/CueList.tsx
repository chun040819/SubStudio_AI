import type { Cue } from '@/api'
import { formatTime } from '@/lib/format'

export function CueList({ cues, locked }: { cues: Cue[]; locked: boolean }) {
  return (
    <aside className="overflow-y-auto border-r text-sm">
      {locked && <p className="text-muted-foreground border-b p-4">Locked while a Job is running.</p>}
      {cues.length === 0 ? (
        <p className="text-muted-foreground p-4">No Cues yet.</p>
      ) : (
        <ol inert={locked} className={locked ? 'opacity-50' : undefined}>
          {cues.map((cue) => (
            <li key={cue.id} className="border-b px-4 py-2">
              <p className="text-muted-foreground text-xs tabular-nums">
                {formatTime(cue.start)} – {formatTime(cue.end)}
              </p>
              <p>{cue.text}</p>
            </li>
          ))}
        </ol>
      )}
    </aside>
  )
}
