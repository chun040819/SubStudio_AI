import { api, isRunning, type Project } from '@/api'
import { UntranslatedNote } from '@/components/DisplayModeToggle'
import { GlassButton } from '@/components/liquid-glass/glass-button'
import { GlassMenu, GlassMenuContent, GlassMenuGroup, GlassMenuItem, GlassMenuSeparator, GlassMenuTrigger } from '@/components/liquid-glass/glass-menu'
import { useI18n } from '@/lib/i18n'
import { displayModeNames } from '@/lib/display'
import { useStore } from '@/store'
import { ChevronDown } from 'lucide-react'

const itemLayout = 'h-auto! min-h-10 py-2 whitespace-normal!'
const formats = [
  { kind: 'srt', label: 'SRT subtitles' },
  { kind: 'vtt', label: 'WebVTT subtitles' },
  { kind: 'ass', label: 'ASS subtitles (styled)' },
] as const

function download(href: string) {
  const link = Object.assign(document.createElement('a'), { href, download: '' })
  link.click()
}

/** Top-bar menu for the current Display Mode; the backend names each download `<project>.<lang>.<ext>`. */
export function ExportMenu({ project }: { project: Project }) {
  const { t } = useI18n()
  const flush = useStore((state) => state.flush)
  const render = useStore((state) => state.render)
  const mode = project.displayMode ?? 'original'
  const rendered = project.render

  return (
    <GlassMenu>
      <GlassMenuTrigger asChild>
        <GlassButton size="sm" material="tinted" icon={<ChevronDown />} iconPosition="end">{t('Export')}</GlassButton>
      </GlassMenuTrigger>
      <GlassMenuContent align="end" className="max-w-[calc(100vw-2rem)]">
        {formats.map(({ kind, label }) => (
          <GlassMenuItem key={kind} className={itemLayout} onSelect={async () => {
            // Pending edits are saved first so the download is never an older copy.
            await flush()
            download(api.exportUrl(project.id, kind, mode))
          }}>
            {t(label)}
          </GlassMenuItem>
        ))}
        <GlassMenuSeparator />
        {/* Progress shows over the preview while the Render Job runs. */}
        <GlassMenuItem className={itemLayout} disabled={isRunning(project)} onSelect={() => void render()}>
          {t('Render MP4 with burned-in subtitles')}
        </GlassMenuItem>
        {rendered && (
          // The finished file needs no flush: it is whatever was last rendered.
          <GlassMenuItem className={itemLayout} onSelect={() => download(api.renderUrl(project.id))}>
            {t('Download rendered MP4 ({mode})', { mode: t(displayModeNames[rendered.displayMode]) })}
          </GlassMenuItem>
        )}
        <GlassMenuGroup className="px-3 empty:hidden">
          <UntranslatedNote project={project} />
        </GlassMenuGroup>
      </GlassMenuContent>
    </GlassMenu>
  )
}
