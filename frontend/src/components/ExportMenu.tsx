import { api, isRunning, type CaptionOptions, type Project } from '@/api'
import { UntranslatedNote } from '@/components/DisplayModeToggle'
import { AppButton } from '@/components/AppButton'
import { DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { useI18n } from '@/lib/i18n'
import { displayModeNames } from '@/lib/display'
import { useStore } from '@/store'
import { ChevronDown } from 'lucide-react'

const itemLayout = 'h-auto! min-h-10 py-2 whitespace-normal!'
const formats = [
  { kind: 'srt', label: 'SRT subtitles', warning: 'Text and timing only.' },
  { kind: 'vtt', label: 'WebVTT subtitles', warning: 'This export contains text and timing. WebVTT styling depends on the player.' },
  { kind: 'ass', label: 'ASS subtitles (styled)', warning: 'Includes effects supported by ASS. Fonts and effect playback depend on the player.' },
] as const

function download(href: string) {
  const link = Object.assign(document.createElement('a'), { href, download: '' })
  link.click()
}

/** Top-bar menu for the current Display Mode; the backend names each download `<project>.<lang>.<ext>`. */
export function ExportMenu({ project, captions }: { project: Project; captions: CaptionOptions }) {
  const { t } = useI18n()
  const flush = useStore((state) => state.flush)
  const render = useStore((state) => state.render)
  const rendered = project.render

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <AppButton size="sm" material="tinted" icon={<ChevronDown />} iconPosition="end">{t('Export')}</AppButton>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="max-w-[calc(100vw-2rem)]">
        {formats.map(({ kind, label, warning }) => (
          <DropdownMenuItem key={kind} className={itemLayout} onSelect={async () => {
            // Pending edits are saved first so the download is never an older copy.
            await flush()
            const state = useStore.getState()
            if (state.current?.id !== project.id || state.saveState !== 'saved') return
            download(api.exportUrl(project.id, kind, state.current.displayMode ?? 'original', captions))
          }}>
            <span className="flex max-w-72 flex-col gap-0.5">
              <span>{t(label)}</span>
              <span className="text-muted-foreground text-xs">{t(warning)}</span>
            </span>
          </DropdownMenuItem>
        ))}
        <DropdownMenuSeparator />
        {/* Progress shows over the preview while the Render Job runs. */}
        <DropdownMenuItem className={itemLayout} disabled={isRunning(project)} onSelect={() => void render(captions)}>
          {t('Render MP4 with burned-in subtitles')}
        </DropdownMenuItem>
        {rendered && (
          // The finished file needs no flush: it is whatever was last rendered.
          <DropdownMenuItem className={itemLayout} onSelect={() => download(api.renderUrl(project.id))}>
            {t('Download rendered MP4 ({mode})', { mode: t(displayModeNames[rendered.displayMode]) })}
          </DropdownMenuItem>
        )}
        <DropdownMenuGroup className="px-3 empty:hidden">
          <UntranslatedNote project={project} />
        </DropdownMenuGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
