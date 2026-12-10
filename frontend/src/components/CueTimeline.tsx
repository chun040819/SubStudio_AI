import { useI18n } from '@/lib/i18n'
import { memo } from 'react'
import type { Cue } from '@/api'
import { formatTime } from '@/lib/format'
import { player, usePlayhead } from '@/lib/player'

const percent = (seconds: number, duration: number) => Math.max(0, Math.min(100, seconds / duration * 100))

const CueBlocks = memo(function CueBlocks({ cues, duration }: { cues: Cue[]; duration: number }) {
  return cues.map((cue) => {
    const start = percent(cue.start, duration)
    const width = percent(cue.end, duration) - start
    return (
      <span
        key={cue.id}
        className="absolute inset-y-1 min-w-px rounded-sm bg-primary/45"
        style={{ left: `${start}%`, width: `${width}%` }}
      />
    )
  })
})

export function CueTimeline({ cues, duration }: { cues: Cue[]; duration: number }) {
  const { t } = useI18n()
  const time = usePlayhead()
  if (duration <= 0) return null

  return (
    <div className="flex shrink-0 items-center gap-3 border-t px-4 py-2 text-xs tabular-nums">
      <span className="text-muted-foreground">{formatTime(time)}</span>
      <div className="relative h-6 flex-1 rounded bg-muted focus-within:ring-2 focus-within:ring-ring">
        <div aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden rounded">
          <CueBlocks cues={cues} duration={duration} />
          <span className="absolute inset-y-0 w-0.5 bg-foreground" style={{ left: `min(${percent(time, duration)}%, calc(100% - 2px))` }} />
        </div>
        <input
          type="range"
          aria-label={t('Cue timeline seek')}
          aria-valuetext={formatTime(time)}
          className="absolute inset-0 size-full cursor-pointer opacity-0"
          min={0}
          max={duration}
          step={0.001}
          value={Math.min(time, duration)}
          onPointerDown={(event) => {
            if (event.button !== 0) return
            event.preventDefault()
            event.currentTarget.focus()
            const { left, width } = event.currentTarget.getBoundingClientRect()
            if (player.video && width > 0) {
              const fraction = Math.max(0, Math.min(1, (event.clientX - left) / width))
              player.video.currentTime = fraction * duration
            }
          }}
          onChange={(event) => {
            if (player.video) player.video.currentTime = event.currentTarget.valueAsNumber
          }}
        />
      </div>
      <span className="text-muted-foreground">{formatTime(duration)}</span>
    </div>
  )
}
