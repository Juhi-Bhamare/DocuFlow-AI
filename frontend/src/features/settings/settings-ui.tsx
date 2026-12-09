import { Link } from 'react-router';
import { Button, Skeleton } from '../../shared/ui/primitives';

export function SettingsLoading({
  error,
  label,
  retry,
}: {
  error?: boolean;
  label: string;
  retry: () => void;
}) {
  return error ? (
    <div role="alert">
      <p>Could not load {label.toLowerCase()}.</p>
      <Button onClick={retry}>Try again</Button>
    </div>
  ) : (
    <Skeleton label={`Loading ${label.toLowerCase()}`} />
  );
}

export function DocumentManagementLink() {
  return (
    <Link to="/documents" className="text-link">
      Manage documents
    </Link>
  );
}
