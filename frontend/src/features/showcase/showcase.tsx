import { CircleAlert, FileText, Info, MousePointer2, Plus } from 'lucide-react';
import { useState } from 'react';
import { Button, Card, Field, Skeleton, State } from '../../shared/ui/primitives';
import { ChoiceMenu, Modal, Tooltip } from '../../shared/ui/overlays';
import { useNotification } from '../../shared/ui/notifications';

const filters = [
  { value: 'all', label: 'All documents' },
  { value: 'recent', label: 'Recent documents' },
] as const;

export function Showcase() {
  const notify = useNotification();
  const [label, setLabel] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [filter, setFilter] = useState<'all' | 'recent'>('all');

  return (
    <div className="page">
      <div className="page-heading">
        <h1>Components</h1>
        <p>Preview the controls and states used across DocuFlow AI.</p>
      </div>
      <div className="showcase-grid">
        <Card className="example">
          <h2>Buttons &amp; inputs</h2>
          <form
            onSubmit={(event) => {
              event.preventDefault();
              setSubmitted(true);
              if (label.trim()) notify('Example submitted.');
            }}
            className="example-form"
          >
            <Field
              label="Document title"
              placeholder="Quarterly report"
              value={label}
              onChange={(event) => setLabel(event.target.value)}
              hint="Enter a title to try the form."
              error={submitted && !label.trim() ? 'Enter a document title.' : undefined}
            />
            <div className="actions">
              <Button type="submit" variant="primary">
                <Plus size={16} aria-hidden="true" /> Submit example
              </Button>
              <Button
                onClick={() => {
                  setLabel('');
                  setSubmitted(false);
                }}
              >
                Reset
              </Button>
            </div>
          </form>
        </Card>
        <Card className="example">
          <h2>Menus &amp; dialogs</h2>
          <p>Try the keyboard controls or open the dialog.</p>
          <div className="actions">
            <ChoiceMenu
              label="Document filter"
              options={filters}
              value={filter}
              onChange={setFilter}
              trigger={<Button>{filters.find((option) => option.value === filter)?.label}</Button>}
            />
            <Modal
              title="Document preview"
              description="This example shows how a focused dialog opens and closes."
              trigger={<Button>Open dialog</Button>}
            >
              <p className="modal-body">
                Press Escape or use the close button to return to the component library.
              </p>
            </Modal>
            <Tooltip label="Helpful information">
              <Button className="icon-button" aria-label="Helpful information">
                <Info size={17} aria-hidden="true" />
              </Button>
            </Tooltip>
          </div>
        </Card>
        <Card className="example">
          <h2>Feedback &amp; loading</h2>
          <Skeleton label="Example loading state" />
          <Button onClick={() => notify('Your notification is ready.')}>
            <MousePointer2 size={16} aria-hidden="true" /> Show notification
          </Button>
        </Card>
        <Card className="example">
          <h2>Empty &amp; error states</h2>
          <div className="state-examples">
            <State icon={<FileText size={18} />} title="No documents">
              New documents will appear here.
            </State>
            <State
              icon={<CircleAlert size={18} />}
              title="Connection lost"
              tone="error"
              action={
                <Button onClick={() => notify('Retry example acknowledged.')}>Retry example</Button>
              }
            >
              A connection is required to load this view.
            </State>
          </div>
        </Card>
      </div>
    </div>
  );
}
