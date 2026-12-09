import {
  ChevronLeft,
  ChevronRight,
  Maximize2,
  Minimize2,
  Minus,
  Plus,
  ScanLine,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Button, Skeleton, State } from '../../shared/ui/primitives';
import { documentApi } from '../documents/document-api';
import type { DocumentItem } from '../documents/document-model';
import type { PDFDocumentProxy } from 'pdfjs-dist';
import worker from 'pdfjs-dist/build/pdf.worker.min.mjs?url';

export function PdfViewer({
  item,
  page,
  onPage,
}: {
  item: DocumentItem;
  page: number;
  onPage: (value: number) => void;
}) {
  const [document, setDocument] = useState<PDFDocumentProxy>();
  const [loadError, setLoadError] = useState('');
  const [reload, setReload] = useState(0);
  const [rendered, setRendered] = useState('');
  const [renderError, setRenderError] = useState('');
  const [full, setFull] = useState(false);
  const [fullscreenError, setFullscreenError] = useState(false);
  const [width, setWidth] = useState(0);
  const [zoom, setZoom] = useState<number | 'fit'>('fit');
  const panel = useRef<HTMLElement>(null);
  const surface = useRef<HTMLDivElement>(null);
  const paper = useRef<HTMLDivElement>(null);
  const current = Math.min(Math.max(page, 1), document?.numPages ?? Math.max(page, 1));
  const renderKey = `${current}:${zoom}:${width}`;

  useEffect(() => {
    const abort = new AbortController();
    let dispose: (() => Promise<void>) | undefined;
    void (async () => {
      try {
        const pdfjs = await import('pdfjs-dist');
        pdfjs.GlobalWorkerOptions.workerSrc = worker;
        const { file } = await documentApi.download(item, abort.signal);
        const bytes = await file.arrayBuffer();
        abort.signal.throwIfAborted();
        const task = pdfjs.getDocument({
          data: bytes,
          enableXfa: false,
          useWasm: false,
          useWorkerFetch: false,
          useSystemFonts: true,
        });
        dispose = () => task.destroy();
        const pdf = await task.promise;
        if (!abort.signal.aborted) setDocument(pdf);
      } catch {
        if (!abort.signal.aborted) setLoadError('The PDF could not be downloaded or opened.');
      }
    })();
    return () => {
      abort.abort();
      void dispose?.().catch(() => undefined);
    };
  }, [item, reload]);

  useEffect(() => {
    const viewport = surface.current;
    if (!viewport) return;
    const observer = new ResizeObserver(([entry]) => {
      const measured = Math.floor(entry?.contentRect.width ?? 0);
      if (measured > 0) setWidth(measured);
    });
    observer.observe(viewport);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const host = paper.current;
    if (!document || !host || !width) return;
    let cancelled = false;
    let cancelRender: (() => void) | undefined;
    void (async () => {
      try {
        const source = await document.getPage(current);
        if (cancelled) return;
        const natural = source.getViewport({ scale: 1 });
        const scale = zoom === 'fit' ? Math.max(0.1, (width - 24) / natural.width) : zoom;
        const viewport = source.getViewport({ scale });
        const ratio = Math.min(
          window.devicePixelRatio || 1,
          2,
          8192 / viewport.width,
          8192 / viewport.height,
          Math.sqrt(12_000_000 / (viewport.width * viewport.height)),
        );
        const canvas = window.document.createElement('canvas');
        canvas.width = Math.ceil(viewport.width * ratio);
        canvas.height = Math.ceil(viewport.height * ratio);
        canvas.style.width = `${viewport.width}px`;
        canvas.style.height = `${viewport.height}px`;
        canvas.setAttribute('role', 'img');
        canvas.setAttribute('aria-label', `Rendered PDF page ${current}`);
        const task = source.render({ canvas, viewport, transform: [ratio, 0, 0, ratio, 0, 0] });
        cancelRender = () => task.cancel();
        await task.promise;
        if (!cancelled) {
          host.replaceChildren(canvas);
          setRendered(renderKey);
        }
      } catch {
        if (!cancelled) setRenderError(renderKey);
      }
    })();
    return () => {
      cancelled = true;
      cancelRender?.();
      host.replaceChildren();
    };
  }, [document, current, renderKey, width, zoom]);

  useEffect(() => {
    function changed() {
      setFull(window.document.fullscreenElement === panel.current);
    }
    window.document.addEventListener('fullscreenchange', changed);
    return () => window.document.removeEventListener('fullscreenchange', changed);
  }, []);

  function resize(delta: number) {
    setZoom((value) =>
      Math.min(3, Math.max(0.25, Math.round(((value === 'fit' ? 1 : value) + delta) * 100) / 100)),
    );
  }

  async function toggleFullscreen() {
    setFullscreenError(false);
    try {
      if (full) await window.document.exitFullscreen();
      else if (panel.current?.requestFullscreen) await panel.current.requestFullscreen();
      else setFullscreenError(true);
    } catch {
      setFullscreenError(true);
    }
  }

  return (
    <section className="workspace-panel pdf-panel" aria-label="PDF viewer" ref={panel}>
      <div className="pdf-toolbar">
        <div role="group" aria-label="Page navigation">
          <Button
            className="icon-button"
            aria-label="Previous page"
            disabled={!document || current <= 1}
            onClick={() => onPage(current - 1)}
          >
            <ChevronLeft size={18} />
          </Button>
          <form
            onSubmit={(event) => {
              event.preventDefault();
              const value = Number(new FormData(event.currentTarget).get('page'));
              if (document && Number.isInteger(value))
                onPage(Math.min(document.numPages, Math.max(1, value)));
            }}
          >
            <input
              key={current}
              name="page"
              type="number"
              min={1}
              max={document?.numPages}
              aria-label="Page number"
              defaultValue={current}
              disabled={!document}
            />
          </form>
          <span aria-label="Total pages">/ {document?.numPages ?? '–'}</span>
          <Button
            className="icon-button"
            aria-label="Next page"
            disabled={!document || current >= document.numPages}
            onClick={() => onPage(current + 1)}
          >
            <ChevronRight size={18} />
          </Button>
        </div>
        <div role="group" aria-label="PDF magnification">
          <Button className="icon-button" aria-label="Zoom out" onClick={() => resize(-0.25)}>
            <Minus size={16} />
          </Button>
          <span aria-live="polite">{zoom === 'fit' ? 'Fit' : `${Math.round(zoom * 100)}%`}</span>
          <Button className="icon-button" aria-label="Zoom in" onClick={() => resize(0.25)}>
            <Plus size={16} />
          </Button>
          <Button className="icon-button" aria-label="Fit to width" onClick={() => setZoom('fit')}>
            <ScanLine size={16} />
          </Button>
          <Button
            className="icon-button"
            aria-label={full ? 'Exit fullscreen' : 'Enter fullscreen'}
            onClick={() => void toggleFullscreen()}
          >
            {full ? <Minimize2 size={16} /> : <Maximize2 size={16} />}
          </Button>
        </div>
      </div>
      {fullscreenError && (
        <p role="alert" className="workspace-feedback">
          Fullscreen is unavailable in this browser.
        </p>
      )}
      <div className="pdf-surface" ref={surface} tabIndex={0} aria-label="PDF page scroll area">
        {loadError ? (
          <State
            icon={<ScanLine size={20} />}
            title="Could not open the PDF"
            action={
              <Button
                onClick={() => {
                  setLoadError('');
                  setDocument(undefined);
                  setReload((value) => value + 1);
                }}
              >
                Retry PDF
              </Button>
            }
          >
            {loadError}
          </State>
        ) : renderError === renderKey && rendered !== renderKey ? (
          <State
            icon={<ScanLine size={20} />}
            title="Could not render this page"
            action={
              <Button
                onClick={() => {
                  setRenderError('');
                  setDocument(undefined);
                  setReload((value) => value + 1);
                }}
              >
                Reload PDF
              </Button>
            }
          >
            Try reloading the document or choose another page.
          </State>
        ) : (
          rendered !== renderKey && <Skeleton label="Rendering PDF page" />
        )}
        <div className="pdf-paper" ref={paper} />
      </div>
    </section>
  );
}
