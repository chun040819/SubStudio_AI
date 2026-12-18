import type { ReactNode } from 'react'

import {
  GlassAccordion,
  GlassAccordionContent,
  GlassAccordionItem,
  GlassAccordionTrigger,
} from '@/components/liquid-glass/glass-accordion'

/** One collapsible section: the installed Glass accordion with a single item (replaces `<details>`). */
export function Disclosure({ summary, children, defaultOpen = false, onOpenChange, className = '' }: {
  summary: ReactNode
  children: ReactNode
  defaultOpen?: boolean
  onOpenChange?: (open: boolean) => void
  className?: string
}) {
  return (
    <GlassAccordion
      variant="tiles"
      className={className}
      defaultValue={defaultOpen ? ['item'] : []}
      onValueChange={(value) => onOpenChange?.(value.length > 0)}
    >
      <GlassAccordionItem value="item">
        <GlassAccordionTrigger>{summary}</GlassAccordionTrigger>
        <GlassAccordionContent>{children}</GlassAccordionContent>
      </GlassAccordionItem>
    </GlassAccordion>
  )
}
