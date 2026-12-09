import { Files, FileText, LayoutGrid, List, RefreshCw, Search, SquareCheckBig } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router';
import { Button, Card, State } from '../../shared/ui/primitives';
import { documentApi } from './document-api';
import { filterDocuments, statuses, statusLabels } from './document-model';
import type { DocumentSort, DocumentStatus } from './document-model';
import { DocumentCollection, LoadState } from './document-ui';
import { useDocumentResource } from './document-resource';
import { UploadPanel } from './upload-panel';

export function Dashboard() {
  const profile = useDocumentResource(documentApi.profile);
  const library = useDocumentResource(documentApi.list);
  const items = library.data;
  return (
    <div className="page">
      <div className="document-welcome">
        <div>
          <h1>Welcome{profile.data ? `, ${profile.data.split(/\s+/)[0]}` : ''}</h1>
          <p>Manage your private PDFs and prepare them for conversations.</p>
        </div>
        <Link to="/documents#upload" className="button button--primary">
          Upload PDFs
        </Link>
      </div>
      {!items ? (
        <LoadState error={library.error} reload={library.reload} label="Loading your workspace" />
      ) : (
        <>
          <div className="document-stats">
            <Card>
              <span className="tile-icon">
                <Files size={19} aria-hidden="true" />
              </span>
              <p>Total documents</p>
              <strong>{items.length}</strong>
            </Card>
            <Card>
              <span className="tile-icon">
                <SquareCheckBig size={19} aria-hidden="true" />
              </span>
              <p>Processed</p>
              <strong>{items.filter((item) => item.status === 'processed').length}</strong>
            </Card>
            <Card>
              <span className="tile-icon">
                <FileText size={19} aria-hidden="true" />
              </span>
              <p>Review required</p>
              <strong>{items.filter((item) => item.requires_review).length}</strong>
            </Card>
          </div>
          <Card className="document-section">
            <div className="document-section-head">
              <h2>Recent documents</h2>
              <Link className="text-link" to="/documents">
                View library
              </Link>
            </div>
            {items.length ? (
              <DocumentCollection items={filterDocuments(items, '', 'all', 'newest').slice(0, 5)} />
            ) : (
              <State
                title="Your workspace is ready"
                icon={<Files size={22} />}
                action={
                  <Link className="button button--primary" to="/documents#upload">
                    Upload your first PDF
                  </Link>
                }
              >
                Add a PDF to start organizing and processing your documents.
              </State>
            )}
          </Card>
        </>
      )}
      <div className="document-quick-actions">
        <Link className="text-link" to="/documents">
          Manage documents
        </Link>
        <Link className="text-link" to="/conversations">
          Find conversations
        </Link>
      </div>
    </div>
  );
}

export function DocumentLibrary() {
  const library = useDocumentResource(documentApi.list);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<DocumentStatus | 'all'>('all');
  const [sort, setSort] = useState<DocumentSort>('newest');
  const [view, setView] = useState<'list' | 'grid'>('list');
  const results = filterDocuments(library.data ?? [], query, filter, sort);

  return (
    <div className="page">
      <div className="page-heading">
        <h1>Documents</h1>
        <p>Upload, organize, and process the PDFs in your workspace.</p>
      </div>
      <UploadPanel onComplete={library.reload} />
      <Card className="document-section" aria-labelledby="library-heading">
        <div className="document-section-head">
          <h2 id="library-heading">Your library</h2>
          <Button variant="ghost" onClick={library.reload}>
            <RefreshCw size={16} aria-hidden="true" />
            Refresh
          </Button>
        </div>
        <div className="document-filters">
          <label className="document-search">
            <Search size={16} aria-hidden="true" />
            <input
              type="search"
              aria-label="Search document names"
              placeholder="Search document names"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
          <select
            aria-label="Filter by processing status"
            value={filter}
            onChange={(event) => setFilter(event.target.value as DocumentStatus | 'all')}
          >
            <option value="all">All statuses</option>
            {statuses.map((status) => (
              <option key={status} value={status}>
                {statusLabels[status]}
              </option>
            ))}
          </select>
          <select
            aria-label="Sort documents"
            value={sort}
            onChange={(event) => setSort(event.target.value as DocumentSort)}
          >
            <option value="newest">Newest first</option>
            <option value="oldest">Oldest first</option>
            <option value="name">Name A–Z</option>
            <option value="size">Largest first</option>
          </select>
          <div className="document-view-buttons" aria-label="Library layout">
            <Button
              className="icon-button"
              aria-label="List view"
              aria-pressed={view === 'list'}
              onClick={() => setView('list')}
            >
              <List size={17} aria-hidden="true" />
            </Button>
            <Button
              className="icon-button"
              aria-label="Grid view"
              aria-pressed={view === 'grid'}
              onClick={() => setView('grid')}
            >
              <LayoutGrid size={17} aria-hidden="true" />
            </Button>
          </div>
        </div>
        {!library.data ? (
          <LoadState error={library.error} reload={library.reload} label="Loading documents" />
        ) : (
          <>
            <p className="document-count" role="status">
              {results.length} {results.length === 1 ? 'document' : 'documents'}
            </p>
            {results.length ? (
              <DocumentCollection items={results} view={view} />
            ) : (
              <State
                icon={<FileText size={22} />}
                title={library.data.length ? 'No matching documents' : 'No documents yet'}
                action={
                  library.data.length ? (
                    <Button
                      onClick={() => {
                        setQuery('');
                        setFilter('all');
                      }}
                    >
                      Clear filters
                    </Button>
                  ) : (
                    <a className="text-link" href="#upload">
                      Go to upload
                    </a>
                  )
                }
              >
                {library.data.length
                  ? 'Try another filename or status.'
                  : 'Choose a PDF or drop it in the upload area.'}
              </State>
            )}
          </>
        )}
      </Card>
    </div>
  );
}
