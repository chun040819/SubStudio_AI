import { Settings2 } from 'lucide-react'

import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { type InterfaceLanguage, setInterfaceLanguage, useI18n } from '@/lib/i18n'
import { setTheme, type ThemePreference, useThemePreference } from '@/lib/theme'

const themes = [
  { value: 'system', label: 'Match system' },
  { value: 'light', label: 'Light' },
  { value: 'dark', label: 'Dark' },
] as const

/** Interface language and color scheme, in one menu so the toolbars stay short. */
export function SettingsMenu() {
  const { language, t } = useI18n()
  const theme = useThemePreference()
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="icon-sm" aria-label={t('Settings')} title={t('Settings')}>
          <Settings2 />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-48">
        <DropdownMenuLabel>{t('Interface language')}</DropdownMenuLabel>
        <DropdownMenuRadioGroup value={language} onValueChange={(value) => setInterfaceLanguage(value as InterfaceLanguage)}>
          <DropdownMenuRadioItem value="zh-TW"><span lang="zh-TW">繁體中文</span></DropdownMenuRadioItem>
          <DropdownMenuRadioItem value="en"><span lang="en">English</span></DropdownMenuRadioItem>
        </DropdownMenuRadioGroup>
        <DropdownMenuSeparator />
        <DropdownMenuLabel>{t('Theme')}</DropdownMenuLabel>
        <DropdownMenuRadioGroup value={theme} onValueChange={(value) => setTheme(value as ThemePreference)}>
          {themes.map((option) => (
            <DropdownMenuRadioItem key={option.value} value={option.value}>{t(option.label)}</DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
