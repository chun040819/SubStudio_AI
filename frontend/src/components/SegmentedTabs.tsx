import type { ReactNode } from 'react'

import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { cn } from '@/lib/utils'

/** A segmented choice over shadcn Tabs (a radio-like picker, no panels). */
export function SegmentedTabs<T extends string>({ options, value, onValueChange, className, 'aria-label': label, stretch }: {
  options: readonly { value: T; label: ReactNode }[]
  value: T | null
  onValueChange: (value: T) => void
  'aria-label': string
  size?: 'sm' | 'md' | 'lg'
  className?: string
  /** Fill the width, each segment equal. */
  stretch?: boolean
}) {
  return (
    <Tabs value={value ?? ''} onValueChange={(next) => onValueChange(next as T)}>
      <TabsList aria-label={label} className={cn(stretch && 'w-full', className)}>
        {options.map((option) => (
          <TabsTrigger key={option.value} value={option.value} className={cn(stretch && 'flex-1')}>
            {option.label}
          </TabsTrigger>
        ))}
      </TabsList>
    </Tabs>
  )
}
