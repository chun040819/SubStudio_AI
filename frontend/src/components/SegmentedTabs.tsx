import type { ReactNode } from 'react'

import { cn } from '@/lib/utils'

/** A segmented choice: switches a value or a view of the same content. */
export function SegmentedTabs<T extends string>({ options, value, onValueChange, className, 'aria-label': label }: {
  options: readonly { value: T; label: ReactNode }[]
  value: T | null
  onValueChange: (value: T) => void
  'aria-label': string
  className?: string
}) {
  return (
    <div role="group" aria-label={label} className={cn('ap-segmented', className)}>
      {options.map((option) => (
        <button key={option.value} type="button" className="ap-segment" aria-pressed={option.value === value}
          onClick={() => onValueChange(option.value)}>
          {option.label}
        </button>
      ))}
    </div>
  )
}
