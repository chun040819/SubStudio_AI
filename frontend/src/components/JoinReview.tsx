import { useEffect, useRef, useState } from 'react'
import { CheckField, TextField } from '@/components/fields'
import { api, type CaptionOptions, type Join, type Project } from '@/api'
import { Play } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import { formatTime } from '@/lib/format'
import { useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

const US = 1_000_000

/** Review where the edit jumps: a proxy of up to 2 s either side of a join, looped. */
export function JoinReview({ project, captions }: { project: Project; captions: CaptionOptions }) {
  const { t } = useI18n()
  const fades = useStore((state) => state.fades)
  const setFades = useStore((state) => state.setFades)
  const [joins, setJoins] = useState<Join[]>([])
  const [reviewing, setReviewing] = useState<{ index: number; url?: string; error?: string } | null>(null)
  const request = useRef<AbortController>(null)
  const cuts = project.cutIntervals?.length ?? 0
  const mode = project.displayMode ?? 'original'

  useEffect(() => {
    const controller = new AbortController()
    void api.timelineJoins(project.id, controller.signal)
      .then((result) => { if (!controller.signal.aborted) setJoins(result.joins) })
      .catch(() => { if (!controller.signal.aborted) setJoins([]) })
    return () => controller.abort()
  }, [project.id, project.revisionId, cuts])

  useEffect(() => () => request.current?.abort(), [])
  useEffect(() => {
    const url = reviewing?.url
    return () => { if (url) URL.revokeObjectURL(url) }
  }, [reviewing?.url])
  // A new cut edit makes the loaded proxy stale.
  useEffect(() => { request.current?.abort(); setReviewing(null) }, [project.revisionId])

  async function review(join: Join) {
    request.current?.abort()
    const controller = new AbortController()
    request.current = controller
    setReviewing({ index: join.index })
    try {
      const clip = await api.editProxy(project.id, mode, captions, fades, join.loop, controller.signal)
      if (!controller.signal.aborted) setReviewing({ index: join.index, url: URL.createObjectURL(clip) })
    } catch (error) {
      if (!controller.signal.aborted) setReviewing({ index: join.index, error: error instanceof Error ? error.message : String(error) })
    }
  }

  return (
    <section aria-label={t('Join review')} className="flex flex-col gap-3 text-sm">
      <h2 className="text-sm font-semibold">{t('Join review')}</h2>
      <div className="flex flex-wrap items-center gap-4">
        <CheckField checked={fades.enabled} onChange={(enabled) => setFades({ ...fades, enabled })} label={t('Audio fades at joins')} />
        <label className="flex items-center gap-2 text-sm">
          {t('Fade length (ms)')}
          <TextField
            type="number" min={1} max={100} step={1} value={String(fades.ms)} disabled={!fades.enabled}
            className="w-24"
            onValueChange={(value) => setFades({ ...fades, ms: Math.min(100, Math.max(1, Math.round(Number(value)) || 10)) })}
          />
        </label>
        <span className="text-muted-foreground text-xs">{t('Fades soften the audio at each join. They never change timing or duration.')}</span>
      </div>
      {!joins.length && <p className="text-muted-foreground">{t('No joins yet. Cut part of the video to review where the edit jumps.')}</p>}
      <ul className="flex flex-wrap gap-2">
        {joins.map((join) => (
          <li key={join.index}>
            <Button size="sm" variant={reviewing?.index === join.index ? 'secondary' : 'outline'}
              disabled={reviewing?.index === join.index && !reviewing.url && !reviewing.error} onClick={() => void review(join)}>
              <Play />{t('Join at {time}', { time: formatTime(join.previewUs / US) })}
            </Button>
          </li>
        ))}
      </ul>
      {reviewing && !reviewing.url && !reviewing.error && (
        <span role="status" className="text-muted-foreground flex items-center gap-2"><Spinner />{t('Preparing proxy…')}</span>
      )}
      {reviewing?.error && <span role="alert" className="text-destructive">{reviewing.error}</span>}
      {reviewing?.url && (
        <div className="flex flex-col gap-1">
          <video src={reviewing.url} controls loop autoPlay className="bg-stage max-h-64 w-fit rounded-md" />
          <span className="text-muted-foreground text-xs">
            {t('Looping up to 2 s either side. This proxy uses the same cuts and captions as the exported video.')}
          </span>
        </div>
      )}
    </section>
  )
}
