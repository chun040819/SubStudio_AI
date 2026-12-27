import { Settings2 } from 'lucide-react'

import { IconButton } from '@/components/AppButton'
import { AppDialog, AppDialogBar, AppDialogContent, AppDialogTrigger } from '@/components/AppDialog'
import { SegmentedTabs } from '@/components/SegmentedTabs'
import { Group } from '@/components/ToolRow'
import { setInterfaceLanguage, useI18n } from '@/lib/i18n'
import { setTheme, useThemePreference } from '@/lib/theme'

const languages = [
  { value: 'zh-TW', label: <span lang="zh-TW">繁體中文</span> },
  { value: 'en', label: <span lang="en">English</span> },
] as const

const themes = [
  { value: 'system', label: 'Match system' },
  { value: 'light', label: 'Light' },
  { value: 'dark', label: 'Dark' },
] as const

/** Interface language and color scheme, in one place so the toolbars stay short. */
export function SettingsMenu({ className }: { className?: string }) {
  const { language, t } = useI18n()
  const theme = useThemePreference()
  return (
    <AppDialog>
      <AppDialogTrigger>
        <IconButton label={t('Settings')} className={className}><Settings2 className="ap-icon" /></IconButton>
      </AppDialogTrigger>
      <AppDialogContent>
        <AppDialogBar title={t('Settings')} dismiss={t('Done')} />
        <div className="ap-sheet-body">
        <Group title={t('Interface language')} form>
          <SegmentedTabs aria-label={t('Interface language')} value={language} options={languages} onValueChange={setInterfaceLanguage} />
        </Group>
        <Group title={t('Theme')} form>
          <SegmentedTabs aria-label={t('Theme')} value={theme} onValueChange={setTheme}
            options={themes.map(({ value, label }) => ({ value, label: t(label) }))} />
        </Group>
        </div>
      </AppDialogContent>
    </AppDialog>
  )
}
