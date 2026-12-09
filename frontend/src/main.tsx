import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { AppRoutes } from './app/routes';
import { NotificationProvider } from './shared/ui/notification-provider';
import { TooltipProvider } from './shared/ui/overlays';
import './app/styles.css';
import './features/auth/auth.css';
import './features/documents/documents.css';
import './features/conversations/workspace.css';
import './features/settings/settings.css';

const root = document.getElementById('root');
if (!root) throw new Error('DocuFlow root element is missing.');

createRoot(root).render(
  <StrictMode>
    <TooltipProvider delayDuration={400}>
      <NotificationProvider>
        <AppRoutes />
      </NotificationProvider>
    </TooltipProvider>
  </StrictMode>,
);
