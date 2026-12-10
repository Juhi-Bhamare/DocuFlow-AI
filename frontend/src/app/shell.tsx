
import * as Dialog from '@radix-ui/react-dialog';
import {
  Files,
  House,
  LayoutGrid,
  Menu,
  MessagesSquare,
  Settings,
  ShieldCheck,
  X,
} from 'lucide-react';
import { useState, useSyncExternalStore } from 'react';
import {
  Link,
  NavLink,
  Outlet,
  useLocation,
  useNavigate,
} from 'react-router';

import { sessionStore } from '../features/auth/session';
import { useAuthAction } from '../features/auth/use-auth-action';
import { ThemeMenu } from '../shared/theme/theme-menu';
import { AccountThemeMenu } from '../features/settings/preference-settings';
import { Button } from '../shared/ui/primitives';

const publicNavigation = [
  { to: '/', label: 'Overview', Icon: House },
];

const workspaceNavigation = [
  { to: '/workspace', label: 'Dashboard', Icon: LayoutGrid },
  { to: '/documents', label: 'Documents', Icon: Files },
  { to: '/conversations', label: 'Conversations', Icon: MessagesSquare },
  { to: '/settings', label: 'Settings', Icon: Settings },
];

const navigation = [
  ...publicNavigation,
  ...workspaceNavigation,
];

type SidebarProps = {
  authenticated: boolean;
  onNavigate?: () => void;
};

function Sidebar({
  authenticated,
  onNavigate,
}: SidebarProps) {
  const items = authenticated
    ? workspaceNavigation
    : publicNavigation;

  return (
    <>
      <Link
        className="brand"
        to={authenticated ? '/workspace' : '/'}
        onClick={onNavigate}
        aria-label="DocuFlow AI home"
      >
        <span className="brand-icon">
          <Files size={21} aria-hidden="true" />
        </span>
        <span>
          DocuFlow <strong>AI</strong>
          <small>Document intelligence</small>
        </span>
      </Link>

      <nav
        aria-label="Main navigation"
        className="navigation"
      >
        <p>{authenticated ? 'Workspace' : 'Explore'}</p>

        {items.map(({ to, label, Icon }) => (
          <NavLink
            key={to}
            to={to}
            end={to !== '/documents' && to !== '/settings'}
            onClick={onNavigate}
            className={({ isActive }) =>
              isActive ? 'selected' : ''
            }
          >
            <Icon size={18} aria-hidden="true" />
            {label}
          </NavLink>
        ))}
      </nav>

      <div className="sidebar-footer">
        <ShieldCheck size={17} aria-hidden="true" />
        <span>
          {authenticated
            ? 'Local-first workspace'
            : 'Privacy-first document AI'}
        </span>
      </div>
    </>
  );
}

export function Shell() {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const { pathname } = useLocation();
  const navigate = useNavigate();

  const session = useSyncExternalStore(
    sessionStore.subscribe,
    sessionStore.getSnapshot,
  );

  const logout = useAuthAction();

  const authenticated = session.status === 'authenticated';
  const anonymous = session.status === 'anonymous';

  const isDocumentWorkspace =
    /^\/documents\/[^/]+\/workspace$/.test(pathname);

  const section =
    navigation.find(
      (item) =>
        item.to === pathname ||
        (item.to !== '/' && pathname.startsWith(item.to + '/')),
    )?.label ??
    (pathname === '/components' ? 'Components' : 'Account');

  return (
    <div
      className={
        isDocumentWorkspace
          ? 'shell shell--workspace'
          : 'shell'
      }
    >
      <a href="#main-content" className="skip-link">
        Skip to content
      </a>

      <aside className="desktop-sidebar">
        <Sidebar authenticated={authenticated} />
      </aside>

      <div className="shell-body">
        <header className="topbar">
          <Dialog.Root
            open={drawerOpen}
            onOpenChange={setDrawerOpen}
          >
            <Dialog.Trigger asChild>
              <Button
                variant="ghost"
                className="icon-button mobile-nav"
                aria-label="Open navigation"
              >
                <Menu size={21} aria-hidden="true" />
              </Button>
            </Dialog.Trigger>

            <Dialog.Portal>
              <Dialog.Overlay className="overlay" />

              <Dialog.Content
                className="drawer"
                aria-describedby={undefined}
              >
                <Dialog.Title className="sr-only">
                  Application navigation
                </Dialog.Title>

                <Sidebar
                  authenticated={authenticated}
                  onNavigate={() => setDrawerOpen(false)}
                />

                <Dialog.Close
                  className="button button--ghost icon-button modal-close"
                  aria-label="Close navigation"
                >
                  <X size={18} aria-hidden="true" />
                </Dialog.Close>
              </Dialog.Content>
            </Dialog.Portal>
          </Dialog.Root>

          <div className="breadcrumbs">
            <span>
              {authenticated ? 'Workspace' : 'DocuFlow AI'}
            </span>
            <span aria-hidden="true">/</span>
            <strong>{section}</strong>
          </div>

          {authenticated ? <AccountThemeMenu /> : <ThemeMenu />}

          {authenticated ? (
            <Button
              busy={logout.busy}
              onClick={() =>
                void logout.run(async () => {
                  await sessionStore.logout();
                  setDrawerOpen(false);
                  navigate('/sign-in', { replace: true });
                })
              }
            >
              Sign out
            </Button>
          ) : (
            anonymous && (
              <Link
                to="/sign-in"
                className="button button--secondary"
              >
                Sign in
              </Link>
            )
          )}
        </header>

        <main id="main-content" tabIndex={-1}>
          {logout.error && (
            <p role="alert" className="shell-auth-error">
              {logout.error}
            </p>
          )}

          <Outlet />
        </main>
      </div>
    </div>
  );
}
