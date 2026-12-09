import { CloudUpload, FileText, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router';
import { Button, Card } from '../../shared/ui/primitives';
import { useNotification } from '../../shared/ui/notifications';
import { documentApi } from './document-api';
import { documentError } from './document-resource';
import { formatSize } from './document-model';
import { validatePdf } from './upload-file';

type Transfer = {
  id: string;
  file: File;
  state: 'queued' | 'uploading' | 'success' | 'failed' | 'cancelled';
  progress: number;
  error?: string;
  documentId?: string;
};

export function UploadPanel({ onComplete }: { onComplete: () => void }) {
  const upload = useRef(new Map<string, AbortController>());
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const input = useRef<HTMLInputElement>(null);
  const [transfers, setTransfers] = useState<Transfer[]>([]);
  const [activeDrop, setDrop] = useState(false);
  const notify = useNotification();

  useEffect(() => {
    const controllers = upload.current;
    return () => {
      controllers.forEach((controller) => controller.abort());
    };
  }, []);

  function update(id: string, attributes: Partial<Transfer>) {
    setTransfers((rows) => rows.map((row) => (row.id === id ? { ...row, ...attributes } : row)));
  }

  async function start(transfer: Transfer) {
    if (upload.current.has(transfer.id)) return;
    const controller = new AbortController();
    let sent = false;
    upload.current.set(transfer.id, controller);
    update(transfer.id, { state: 'queued', error: undefined, progress: 0 });
    try {
      const issue = await validatePdf(transfer.file);
      controller.signal.throwIfAborted();
      if (issue) {
        update(transfer.id, { state: 'failed', error: issue });
        return;
      }
      const request = queue.current.then(() => {
        controller.signal.throwIfAborted();
        sent = true;
        update(transfer.id, { state: 'uploading' });
        return documentApi.upload(transfer.file, controller.signal, (progress) =>
          update(transfer.id, { progress }),
        );
      });
      queue.current = request.catch(() => undefined);
      const documentId = await request;
      update(transfer.id, { state: 'success', progress: 100, documentId });
      notify('PDF uploaded.');
      onComplete();
    } catch (error) {
      if (controller.signal.aborted) {
        update(transfer.id, { state: 'cancelled' });
        // The server may already have accepted the upload.
        if (sent) onComplete();
      } else {
        update(transfer.id, { state: 'failed', error: documentError(error) });
      }
    } finally {
      upload.current.delete(transfer.id);
    }
  }

  function selectFiles(files: FileList | null) {
    if (!files?.length) return;
    const next = Array.from(files, (file): Transfer => ({
      id: crypto.randomUUID(),
      file,
      state: 'queued',
      progress: 0,
    }));
    setTransfers((rows) => [...next, ...rows]);
    for (const transfer of next) void start(transfer);
  }

  return (
    <Card className="upload-card" id="upload" aria-labelledby="upload-heading">
      <h2 id="upload-heading">Upload documents</h2>
      <div
        className="upload-drop"
        data-active={activeDrop}
        onDragOver={(event) => {
          event.preventDefault();
          event.dataTransfer.dropEffect = 'copy';
          setDrop(true);
        }}
        onDragLeave={(event) => {
          if (
            !(event.relatedTarget instanceof Node) ||
            !event.currentTarget.contains(event.relatedTarget)
          )
            setDrop(false);
        }}
        onDrop={(event) => {
          event.preventDefault();
          setDrop(false);
          selectFiles(event.dataTransfer.files);
        }}
      >
        <span className="tile-icon">
          <CloudUpload size={22} aria-hidden="true" />
        </span>
        <strong>Drop your PDFs here</strong>
        <p>PDF files up to 10 MiB each.</p>
        <input
          hidden
          ref={input}
          type="file"
          accept=".pdf,application/pdf"
          multiple
          aria-label="PDF files"
          onChange={(event) => {
            selectFiles(event.currentTarget.files);
            event.currentTarget.value = '';
          }}
        />
        <Button variant="primary" onClick={() => input.current?.click()}>
          Choose PDFs
        </Button>
      </div>
      {transfers.length > 0 && (
        <ul className="upload-results" aria-label="Upload activity">
          {transfers.map((item) => (
            <li key={item.id}>
              <FileText size={18} aria-hidden="true" />
              <div>
                <strong>{item.file.name}</strong>
                <p>
                  {formatSize(item.file.size)} ·{' '}
                  {item.state === 'queued'
                    ? 'Queued'
                    : item.state === 'uploading'
                      ? item.progress === 100
                        ? 'Waiting for server'
                        : `Uploading ${item.progress}%`
                      : item.state === 'success'
                        ? 'Uploaded'
                        : item.state === 'failed'
                          ? 'Upload failed'
                          : 'Upload cancelled'}
                </p>
                {item.state === 'uploading' && (
                  <progress
                    max={100}
                    value={item.progress}
                    aria-label={`Upload progress for ${item.file.name}`}
                  />
                )}
                {item.error && (
                  <p role="alert" className="document-error">
                    {item.error}
                  </p>
                )}
              </div>
              {item.state === 'uploading' || item.state === 'queued' ? (
                <Button
                  variant="ghost"
                  className="icon-button"
                  aria-label={`Cancel upload for ${item.file.name}`}
                  onClick={() => upload.current.get(item.id)?.abort()}
                >
                  <X size={17} aria-hidden="true" />
                </Button>
              ) : item.documentId ? (
                <Link className="text-link" to={`/documents/${item.documentId}`}>
                  View PDF
                </Link>
              ) : (
                <Button onClick={() => void start(item)}>Retry</Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
