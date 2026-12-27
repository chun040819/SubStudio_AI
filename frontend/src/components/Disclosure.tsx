import { ChevronDown } from 'lucide-react'
import type { ReactNode } from 'react'

import { cn } from '@/lib/utils'

/** One collapsible section over native `<details>`. */
export function Disclosure({ summary, children, defaultOpen = false, onOpenChange, className }: {
  summary: ReactNode
  children: ReactNode
  defaultOpen?: boolean
  onOpenChange?: (open: boolean) => void
  className?: string
}) {
  return (
    <details open={defaultOpen} className={cn('ap-disclosure', className)} onToggle={(event) => onOpenChange?.(event.currentTarget.open)}>
      <summary>
        <span className="min-w-0 break-words">{summary}</span>
        <ChevronDown className="ap-icon" aria-hidden="true" />
      </summary>
      {children}
    </details>
  )
}
