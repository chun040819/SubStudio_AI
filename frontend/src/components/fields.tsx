import { ChevronDown } from 'lucide-react'
import type { ComponentProps, ReactNode } from 'react'

import { cn } from '@/lib/utils'

// Native controls styled by the design system. They translate the app's call shape
// (label text, option lists, plain-value callbacks) and hold no state.

export function CheckField({ label, hideLabel, onChange, checked, disabled, name }: {
  label: string
  /** Keep the label for screen readers only (a bare box in a dense row). */
  hideLabel?: boolean
  checked: boolean
  onChange: (checked: boolean) => void
  disabled?: boolean
  name?: string
}) {
  return (
    <label className="ap-checkfield">
      <input type="checkbox" className="ap-check" name={name} checked={checked} disabled={disabled}
        onChange={(event) => onChange(event.target.checked)} />
      <span className={hideLabel ? 'sr-only' : 'min-w-0'}>{label}</span>
    </label>
  )
}

export type SelectOption = { value: string; label: string; disabled?: boolean }

export function SelectField({ label, options, value, onChange, disabled, className }: {
  label: ReactNode
  options: SelectOption[]
  value: string
  onChange: (value: string) => void
  disabled?: boolean
  className?: string
}) {
  return (
    <label className={cn('ap-label', className)}>
      <span>{label}</span>
      <span className="ap-select">
        <select className="ap-input" value={value} disabled={disabled} onChange={(event) => onChange(event.target.value)}>
          {options.map((option) => (
            <option key={option.value} value={option.value} disabled={option.disabled}>{option.label}</option>
          ))}
        </select>
        <ChevronDown className="ap-icon" aria-hidden="true" />
      </span>
    </label>
  )
}

export function TextField({ onValueChange, className, ...rest }: ComponentProps<'input'> & {
  onValueChange?: (value: string) => void
}) {
  return <input className={cn('ap-input', className)} onChange={(event) => onValueChange?.(event.target.value)} {...rest} />
}

export function RangeSlider({ label, value, onChange, min = 0, max = 100, step = 1, showValue = true, disabled }: {
  label: string
  value: number
  onChange: (value: number) => void
  min?: number
  max?: number
  step?: number
  showValue?: boolean
  disabled?: boolean
}) {
  const range = (
    <input type="range" className="ap-range" aria-label={label} min={min} max={max} step={step} value={value} disabled={disabled}
      onChange={(event) => onChange(event.target.valueAsNumber)} />
  )
  if (!showValue) return range
  return (
    <div>
      <div className="flex justify-between gap-2 text-xs">
        <span className="text-muted-foreground">{label}</span>
        <span className="tabular-nums">{value}</span>
      </div>
      {range}
    </div>
  )
}
