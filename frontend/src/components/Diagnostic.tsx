import { ChevronRight } from 'lucide-react'

import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { cn } from '@/lib/utils'
import { type Message, useI18n } from '@/lib/i18n'

const knownDetails = new Map<string, Message>([
  ['Cannot reach the SubStudio backend. Is it running?', 'Cannot reach the SubStudio backend. Is it running?'],
  ['This file exceeds the 2 GB upload limit', 'This file exceeds the 2 GB upload limit'],
  ['Only MP4, MOV or WebM video is supported', 'Only MP4, MOV or WebM video is supported'],
  ['This video exceeds the 2 hour duration limit', 'This video exceeds the 2 hour duration limit'],
  ['The upload was interrupted. Try again.', 'The upload was interrupted. Try again.'],
  ['The video could not be read; the file may be corrupt or incomplete', 'The video could not be read; the file may be corrupt or incomplete'],
  ['This video has no audio track. Choose a video with audio', 'This video has no audio track. Choose a video with audio'],
  ['The Project changed. Reopen it before trying again', 'The Project changed. Reopen it before trying again'],
  ['The file has no video stream', 'The file has no video stream'],
  ['This video has no audio track, so there is no speech to transcribe', 'This video has no audio track, so there is no speech to transcribe'],
  ['The iAI gateway rejected the API key', 'The service rejected the API key. Check the iAI configuration.'],
  ['Cannot reach the iAI gateway; check the network and API_BASE_URL', 'Could not reach the iAI service. Check the network connection.'],
  ['API_KEY is not set in .env', 'Check the iAI API key configuration.'],
  ['ffmpeg was built without libass, so it cannot burn in subtitles; install ffmpeg-full and set FFMPEG_BIN', 'Check the FFmpeg installation and subtitle support.'],
])

function describe(detail: string): Message | undefined {
  if (/^Allow (audio|subtitleText|ocrText|images) for .+ in this Project's AI permissions$/.test(detail)) {
    return 'Allow this data type in AI permissions to continue.'
  }
  if (detail === 'The AI destination changed; reload AI permissions') {
    return 'The AI destination changed. Refresh AI permissions.'
  }
  if (detail === "The AI destination changed; check this Project's AI permissions and start a new Job") {
    return 'The AI destination changed. Check AI permissions and start a new job.'
  }
  if (detail === 'The iAI gateway returned HTTP 429') return 'The AI provider returned a rate limit.'
  if (/^Upload failed \(HTTP \d{3}\)$/.test(detail)) return 'Upload failed'
  if (/^Request failed \(HTTP \d{3}\)$/.test(detail)) return 'Request failed'
  return knownDetails.get(detail)
}

export function Diagnostic({ detail, summary, fallback = 'Something went wrong.', className = '', announce = true }: {
  detail: string | null
  summary?: string
  fallback?: Message
  className?: string
  announce?: boolean
}) {
  const { t } = useI18n()
  const known = detail ? describe(detail) : undefined
  return (
    <div className={cn('min-w-0 text-sm', className)}>
      <p role={announce ? 'alert' : undefined} className="text-destructive">
        {summary ?? t(known ?? fallback)}
        {summary && known && <span className="block">{t(known)}</span>}
      </p>
      {detail && known !== detail && (
        <Collapsible className="group/details text-muted-foreground pointer-events-auto mt-1">
          <CollapsibleTrigger className="hover:text-foreground inline-flex items-center gap-1 rounded text-xs">
            <ChevronRight className="size-3.5 transition-transform group-data-[state=open]/details:rotate-90" />
            {t('Technical details')}
          </CollapsibleTrigger>
          <CollapsibleContent>
            <pre className="bg-muted mt-1 max-h-40 overflow-auto rounded-md p-2 font-mono text-xs break-all whitespace-pre-wrap">{detail}</pre>
          </CollapsibleContent>
        </Collapsible>
      )}
    </div>
  )
}
