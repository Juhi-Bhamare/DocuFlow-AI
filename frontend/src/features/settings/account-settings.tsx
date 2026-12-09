import { Trash2 } from 'lucide-react';
import { ApiError } from '../../shared/api/client';
import { Button, Card, Field } from '../../shared/ui/primitives';
import { Modal } from '../../shared/ui/overlays';
import { AuthFeedback, PasswordField } from '../auth/auth-layout';
import { secondsLeft, useAuthAction, useClock } from '../auth/use-auth-action';
import { field } from '../auth/validation';
import { settingsApi } from './settings-api';
import { useEndSession } from './settings-hooks';
import { DocumentManagementLink } from './settings-ui';

export const deleteConfirmation = 'DELETE MY ACCOUNT';

export function AccountSettings() {
  const action = useAuthAction();
  const wait = secondsLeft(action.limitedUntil, useClock());
  const endSession = useEndSession();

  return (
    <Card className="settings-danger" aria-labelledby="delete-heading">
      <h2 id="delete-heading">Delete account</h2>
      <p>
        Account deletion is permanent and signs you out everywhere. Remove all documents you own and
        resolve associated review records before deleting your account.
      </p>
      <div className="settings-actions">
        <DocumentManagementLink />
        <Modal
          title="Permanently delete your account?"
          description="This removes your account and account preferences. The action cannot be undone."
          trigger={
            <Button className="settings-danger-button" onClick={action.clearError}>
              <Trash2 size={17} aria-hidden="true" />
              Delete account
            </Button>
          }
        >
          <form
            className="settings-form"
            onSubmit={(event) => {
              event.preventDefault();
              const data = new FormData(event.currentTarget);
              const confirmation = field(data, 'confirmation');
              void action.run(async () => {
                if (confirmation !== deleteConfirmation)
                  throw new Error(`Type ${deleteConfirmation} exactly as shown.`);
                try {
                  endSession(await settingsApi.remove(field(data, 'password'), confirmation));
                } catch (error) {
                  if (error instanceof ApiError && error.status === 409) {
                    throw new Error(
                      'Delete your documents and resolve existing review records before trying again.',
                      { cause: error },
                    );
                  }
                  throw error;
                }
              }, 'Could not delete the account. Check your current password and try again.');
            }}
          >
            <PasswordField label="Current password" />
            <Field label="Type DELETE MY ACCOUNT" name="confirmation" required autoComplete="off" />
            <DocumentManagementLink />
            <AuthFeedback error={action.error} wait={wait} />
            <Button
              className="settings-danger-button"
              variant="primary"
              type="submit"
              busy={action.busy}
              disabled={wait > 0}
            >
              Permanently delete account
            </Button>
          </form>
        </Modal>
      </div>
    </Card>
  );
}
