import type { ComponentProps, ReactNode } from 'react'

import { Button } from '@/components/ui/button'

/**
 * The app's button over shadcn `Button`. `material="tinted"` is the primary action;
 * the default is the outlined secondary one. `icon` sits beside the label.
 */
export function AppButton({ material, size = 'sm', icon, iconPosition = 'start', variant, children, asChild, ...rest }: Omit<ComponentProps<typeof Button>, 'size'> & {
  material?: 'tinted' | 'clear'
  size?: 'sm' | 'md' | 'lg' | 'xl'
  icon?: ReactNode
  iconPosition?: 'start' | 'end'
}) {
  const shown = variant ?? (material === 'tinted' ? 'default' : 'outline')
  const mapped = size === 'sm' ? 'sm' : size === 'md' ? 'default' : 'lg'
  if (asChild) return <Button asChild variant={shown} size={mapped} {...rest}>{children}</Button>
  return (
    <Button variant={shown} size={mapped} {...rest}>
      {iconPosition === 'start' && icon}
      {children}
      {iconPosition === 'end' && icon}
    </Button>
  )
}
