import { api, type Project } from '@/api'
import { UntranslatedNote } from '@/components/DisplayModeToggle'
import { useStore } from '@/store'

const FORMATS = [
  { kind: 'srt', label: 'SRT subtitles' },
  { kind: 'vtt', label: 'WebVTT subtitles' },
] as const

/** Top-bar menu for the current Display Mode; the backend names each download `<project>.<lang>.<ext>`. */
export function ExportMenu({ project }: { project: Project }) {
  const flush = useStore((state) => state.flush)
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
      <ul className="bg-popover absolute right-0 z-10 mt-1 w-56 rounded-md border p-1 shadow-md">
        {FORMATS.map(({ kind, label }) => (
          <li key={kind}>
            <a
              className="hover:bg-accent block rounded px-3 py-1.5 text-sm"
              href={api.exportUrl(project.id, kind, project.displayMode ?? 'original')}
              download
              onClick={download}
            >
              {label}
            </a>
          </li>
        ))}
        <li className="px-3 py-1.5 empty:hidden">
          <UntranslatedNote project={project} />
        </li>
      </ul>
    </details>
  )
}
