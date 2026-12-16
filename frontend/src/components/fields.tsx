import { useId, type ComponentProps, type ReactNode } from 'react'

import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Slider } from '@/components/ui/slider'
import { cn } from '@/lib/utils'

// Thin call-site adapters over shadcn controls: they only translate the app's
// call shape (label text, option lists, plain-value callbacks).

export function CheckField({ label, hideLabel, onChange, checked, disabled, name }: {
  label: string
  /** Keep the label for screen readers only (a bare box in a dense row). */
  hideLabel?: boolean
  checked: boolean
  onChange: (checked: boolean) => void
  disabled?: boolean
  name?: string
}) {
  const id = useId()
  return (
    <span className="inline-flex items-center gap-2">
      <Checkbox id={id} name={name} checked={checked} disabled={disabled} onCheckedChange={(next) => onChange(next === true)} />
      <label htmlFor={id} className={hideLabel ? 'sr-only' : 'text-sm'}>{label}</label>
    </span>
  )
}

export type SelectOption = { value: string; label: ReactNode; disabled?: boolean }

// Radix Select forbids an empty-string item value, so '' travels as this sentinel.
const NONE = '__none__'

export function SelectField({ label, options, value, onChange, disabled, className = 'w-56', placeholder }: {
  label: ReactNode
  options: SelectOption[]
  value: string
  onChange: (value: string) => void
  disabled?: boolean
  className?: string
  placeholder?: string
}) {
  const id = useId()
  return (
    <div className={cn('flex flex-col gap-1.5', className)}>
      <label htmlFor={id} className="text-sm font-medium">{label}</label>
      <Select value={value === '' ? NONE : value} disabled={disabled} onValueChange={(next) => onChange(next === NONE ? '' : next)}>
        <SelectTrigger id={id} className="w-full">
          <SelectValue placeholder={placeholder} />
        </SelectTrigger>
        <SelectContent>
          {options.map((option) => (
            <SelectItem key={option.value} value={option.value === '' ? NONE : option.value} disabled={option.disabled}>
              {option.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  )
}

export function TextField({ size: _size, clearable: _clearable, onValueChange, onChange, className, ...rest }: Omit<ComponentProps<typeof Input>, 'size'> & {
  size?: 'sm' | 'md' | 'lg'
  clearable?: boolean
  onValueChange?: (value: string) => void
}) {
  return (
    <Input
      className={className}
      onChange={(event) => {
        onChange?.(event)
        onValueChange?.(event.target.value)
      }}
      {...rest}
    />
  )
}

export function RangeSlider({ label, value = 0, onChange, min = 0, max = 100, step = 1, showValue = true, name, size: _size }: {
  label?: string
  value?: number
  onChange?: (value: number) => void
  min?: number
  max?: number
  step?: number
  showValue?: boolean
  name?: string
  size?: 'sm' | 'md' | 'lg' | 'xl'
}) {
  return (
    <div className="flex flex-col gap-1.5">
      {(label || showValue) && (
        <div className="flex justify-between text-xs">
          <span className="text-muted-foreground">{label}</span>
          {showValue && <span className="tabular-nums">{value}</span>}
        </div>
      )}
      <Slider
        aria-label={label}
        name={name}
        min={min}
        max={max}
        step={step}
        value={[value]}
        onValueChange={([next]) => onChange?.(next)}
      />
    </div>
  )
}
