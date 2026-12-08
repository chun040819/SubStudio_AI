import type { Project } from '@/api'

const FORMATS = [
  { kind: 'srt', label: 'SRT subtitles' },
  { kind: 'vtt', label: 'WebVTT subtitles' },
] as const

/** Top-bar menu; the backend names each download `<project>.<lang>.<ext>`. */
export function ExportMenu({ project }: { project: Project }) {
  return (
    <details className="relative">
      <summary className="hover:bg-accent cursor-pointer list-none rounded-md px-3 py-1.5 text-sm font-medium">
        Export ▾
      </summary>
      <ul className="bg-popover absolute right-0 z-10 mt-1 min-w-44 rounded-md border p-1 shadow-md">
        {FORMATS.map(({ kind, label }) => (
          <li key={kind}>
            <a
              className="hover:bg-accent block rounded px-3 py-1.5 text-sm"
              href={`/api/projects/${project.id}/export/${kind}?mode=original`}
              download
            >
              {label}
            </a>
          </li>
        ))}
      </ul>
    </details>
  )
}
