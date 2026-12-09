import { ChevronsUpDown, Monitor, Moon, Sun } from 'lucide-react';
import { ChoiceMenu } from '../ui/overlays';
import { Button } from '../ui/primitives';
import { setTheme, useTheme } from './preference';

const choices = [
  { value: 'system', label: 'System', icon: <Monitor size={16} aria-hidden="true" /> },
  { value: 'light', label: 'Light', icon: <Sun size={16} aria-hidden="true" /> },
  { value: 'dark', label: 'Dark', icon: <Moon size={16} aria-hidden="true" /> },
] as const;

export function ThemeMenu() {
  const theme = useTheme();
  const selection = choices.find((choice) => choice.value === theme) ?? choices[0];
  return (
    <ChoiceMenu
      label="Appearance"
      value={theme}
      options={choices}
      onChange={setTheme}
      trigger={
        <Button
          variant="ghost"
          aria-label={`Appearance: ${selection.label}`}
          className="appearance-button"
        >
          {selection.icon}
          <span>{selection.label}</span>
          <ChevronsUpDown size={14} aria-hidden="true" />
        </Button>
      }
    />
  );
}
