import { Captions, Download, FileText } from 'lucide-react'
import { api, isRunning, type CaptionOptions, type Project } from '@/api'
import { AppButton } from '@/components/AppButton'
import { UntranslatedNote } from '@/components/DisplayModeToggle'
import { Group, ToolRow } from '@/components/ToolRow'
import { displayModeNames } from '@/lib/display'
import { formatDuration } from '@/lib/format'
import { useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

const formats = [
  { kind: 'srt', label: 'SRT subtitles', detail: 'Text and timing only.' },
  { kind: 'vtt', label: 'WebVTT subtitles', detail: 'This export contains text and timing. WebVTT styling depends on the player.' },
  { kind: 'ass', label: 'ASS subtitles (styled)', detail: 'Includes effects supported by ASS. Fonts and effect playback depend on the player.' },
] as const

function download(href: string) {
  const link = Object.assign(document.createElement('a'), { href, download: '' })
  link.click()
}

/** Exports in the current Display Mode; the backend names each download `<project>.<lang>.<ext>`. */
export function ExportSection({ project, captions }: { project: Project; captions: CaptionOptions }) {
  const { t } = useI18n()
  const flush = useStore((state) => state.flush)
  const render = useStore((state) => state.render)
  const rendered = project.render
  const { width, height, durationSec, codec, hasAudio } = project.video
  const facts = [
    [t('Duration'), formatDuration(durationSec)],
    [t('Resolution'), `${width}×${height}`],
    [t('Codec'), codec],
    [t('Audio'), t(hasAudio ? 'Yes' : 'No audio track')],
  ]

  return (
    <>
      <Group title={t('Video')} footnote={<UntranslatedNote project={project} />}>
        <div className="ap-form">
          {/* Progress shows over the preview while the Render Job runs. */}
          <AppButton wide variant="primary" disabled={isRunning(project)} onClick={() => void render(captions)}>
            {t('Render MP4 with burned-in subtitles')}
          </AppButton>
        </div>
        {rendered && (
          // The finished file needs no flush: it is whatever was last rendered.
          <ToolRow icon={<Download className="ap-icon" />} chevron={false} onClick={() => download(api.renderUrl(project.id))}
            title={t('Download rendered MP4 ({mode})', { mode: t(displayModeNames[rendered.displayMode]) })} />
        )}
      </Group>
      <Group title={t('Subtitle files')}>
        {formats.map(({ kind, label, detail }) => (
          <ToolRow key={kind} chevron={false} title={t(label)} detail={t(detail)}
            icon={kind === 'ass' ? <Captions className="ap-icon" /> : <FileText className="ap-icon" />}
            onClick={async () => {
              // Pending edits are saved first so the download is never an older copy.
              await flush()
              const state = useStore.getState()
              if (state.current?.id !== project.id || state.saveState !== 'saved') return
              download(api.exportUrl(project.id, kind, state.current.displayMode ?? 'original', captions))
            }} />
        ))}
      </Group>
      <Group title={t('Source video')}>
        {facts.map(([name, value]) => (
          <div key={name} className="ap-row"><span className="ap-row-text">{name}</span><span className="ap-row-value">{value}</span></div>
        ))}
      </Group>
    </>
  )
}
