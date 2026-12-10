
import {
  Palette,
  ShieldCheck,
  UserRound,
  UserRoundX,
} from 'lucide-react';
import { NavLink, Outlet } from 'react-router';

const sections = [
  {
    to: '/settings',
    label: 'Profile',
    description: 'Personal and contact information',
    Icon: UserRound,
  },
  {
    to: '/settings/security',
    label: 'Security',
    description: 'Password and active sessions',
    Icon: ShieldCheck,
  },
  {
    to: '/settings/preferences',
    label: 'Preferences',
    description: 'Appearance and AI language',
    Icon: Palette,
  },
  {
    to: '/settings/account',
    label: 'Account management',
    description: 'Manage your account and data',
    Icon: UserRoundX,
  },
];

export function SettingsLayout() {
  return (
    <div className="page settings-page">
      <div className="page-heading settings-page-heading">
        <div className="settings-eyebrow">
          <ShieldCheck size={16} aria-hidden="true" />
          Your account, your control
        </div>

        <h1>Settings</h1>

        <p>
          Personalize your DocuFlow AI experience,
          manage your account and keep your
          workspace secure.
        </p>
      </div>

      <div className="settings-layout">
        <nav
          aria-label="Settings sections"
          className="settings-nav"
        >
          <p className="settings-nav-heading">
            ACCOUNT SETTINGS
          </p>

          {sections.map(
            ({ to, label, description, Icon }) => (
              <NavLink
                end
                key={to}
                to={to}
                aria-label={label}
                className={({ isActive }) =>
                  isActive ? 'selected' : ''
                }
              >
                <span className="settings-nav-icon">
                  <Icon size={18} aria-hidden="true" />
                </span>

                <span className="settings-nav-content">
                  <strong>{label}</strong>
                  <small>{description}</small>
                </span>
              </NavLink>
            ),
          )}
        </nav>

        <div className="settings-main">
          <Outlet />
        </div>
      </div>

      <div className="settings-privacy-note">
        <ShieldCheck size={19} aria-hidden="true" />

        <div>
          <strong>Privacy-first workspace</strong>
          <p>
            Your documents and AI conversations are
            processed within your local DocuFlow
            environment.
          </p>
        </div>
      </div>
    </div>
  );
}
