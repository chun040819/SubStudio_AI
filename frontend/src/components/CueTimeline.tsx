import type { Cue } from '@/api'
import { formatTime } from '@/lib/format'
import { player, usePlayhead } from '@/lib/player'

export function CueTimeline({ cues, duration }: { cues: Cue[]; duration: number }) {
  const time = usePlayhead()
  if (duration <= 0) return null
  const percent = (seconds: number) => Math.max(0, Math.min(100, seconds / duration * 100))

  return (
    <div className="flex shrink-0 items-center gap-3 border-t px-4 py-2 text-xs tabular-nums">
      <span className="text-muted-foreground">{formatTime(time)}</span>
      <div className="relative h-6 flex-1 rounded bg-muted focus-within:ring-2 focus-within:ring-ring">
        <div aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden rounded">
          {cues.map((cue) => (
            <span
              key={cue.id}
              className="absolute inset-y-1 min-w-px rounded-sm bg-primary/45"
              style={{ left: `${percent(cue.start)}%`, width: `${percent(cue.end) - percent(cue.start)}%` }}
            />
          ))}
          <span className="absolute inset-y-0 w-0.5 bg-foreground" style={{ left: `min(${percent(time)}%, calc(100% - 2px))` }} />
        </div>
        <input
          type="range"
          aria-label="Cue timeline seek"
          aria-valuetext={formatTime(time)}
          className="absolute inset-0 size-full cursor-pointer opacity-0"
          min={0}
          max={duration}
          step={0.001}
          value={Math.min(time, duration)}
          onChange={(event) => {
            if (player.video) player.video.currentTime = event.currentTarget.valueAsNumber
          }}
        />
      </div>
      <span className="text-muted-foreground">{formatTime(duration)}</span>
    </div>
  )
}
