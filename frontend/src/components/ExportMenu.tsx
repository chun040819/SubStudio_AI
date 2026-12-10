import { api, isRunning, type DisplayMode, type Project } from '@/api'
import { UntranslatedNote } from '@/components/DisplayModeToggle'
import { useStore } from '@/store'

const FORMATS = [
  { kind: 'srt', label: 'SRT subtitles' },
  { kind: 'vtt', label: 'WebVTT subtitles' },
  { kind: 'ass', label: 'ASS subtitles (styled)' },
] as const

const MODE_NAMES: Record<DisplayMode, string> = { original: 'Original', translation: 'Translation', bilingual: 'Bilingual' }
const ITEM = 'hover:bg-accent block w-full rounded px-3 py-1.5 text-left text-sm'

/** Top-bar menu for the current Display Mode; the backend names each download `<project>.<lang>.<ext>`. */
export function ExportMenu({ project }: { project: Project }) {
  const flush = useStore((state) => state.flush)
  const render = useStore((state) => state.render)
  const running = isRunning(project)
  const mode = project.displayMode ?? 'original'
  // Pending edits are saved first so the download is never an older copy.
  const download = async (event: React.MouseEvent<HTMLAnchorElement>) => {
    event.preventDefault()
    const href = event.currentTarget.href
    await flush()
    const link = Object.assign(document.createElement('a'), { href, download: '' })
    link.click()
  }
  return (
    <details className="relative">
      <summary className="hover:bg-accent cursor-pointer list-none rounded-md px-3 py-1.5 text-sm font-medium">
        Export ▾
      </summary>
      <ul className="bg-popover absolute right-0 z-10 mt-1 w-64 rounded-md border p-1 shadow-md">
        {FORMATS.map(({ kind, label }) => (
          <li key={kind}>
            <a className={ITEM} href={api.exportUrl(project.id, kind, mode)} download onClick={download}>
              {label}
            </a>
          </li>
        ))}
        <li className="my-1 border-t" role="separator" />
        <li>
          {/* Progress shows over the preview while the Render Job runs. */}
          <button type="button" className={`${ITEM} disabled:opacity-50`} disabled={running} onClick={() => void render()}>
            Render MP4 with burned-in subtitles
          </button>
        </li>
        {project.render && (
          <li>
            {/* The finished file needs no flush: it is whatever was last rendered. */}
            <a className={ITEM} href={api.renderUrl(project.id)} download>
              Download rendered MP4 ({MODE_NAMES[project.render.displayMode]})
            </a>
          </li>
        )}
        <li className="px-3 py-1.5 empty:hidden">
          <UntranslatedNote project={project} />
        </li>
      </ul>
    </details>
  )
}
