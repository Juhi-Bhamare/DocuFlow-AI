import { Palette, ShieldCheck, UserRound, UserRoundX } from 'lucide-react';
import { NavLink, Outlet } from 'react-router';

const sections = [
  { to: '/settings', label: 'Profile', Icon: UserRound },
  { to: '/settings/security', label: 'Security', Icon: ShieldCheck },
  { to: '/settings/preferences', label: 'Preferences', Icon: Palette },
  { to: '/settings/account', label: 'Account management', Icon: UserRoundX },
];

export function SettingsLayout() {
  return (
    <div className="page settings-page">
      <div className="page-heading">
        <h1>Settings</h1>
        <p>Manage your profile, security, and account preferences.</p>
      </div>
      <div className="settings-layout">
        <nav aria-label="Settings sections" className="settings-nav">
          {sections.map(({ to, label, Icon }) => (
            <NavLink
              end
              key={to}
              to={to}
              className={({ isActive }) => (isActive ? 'selected' : '')}
            >
              <Icon size={18} aria-hidden="true" />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="settings-main">
          <Outlet />
        </div>
      </div>
    </div>
  );
}
