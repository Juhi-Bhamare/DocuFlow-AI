
import {
  ArrowRight,
  Files,
  FileText,
  FileSearch,
  LayoutGrid,
  List,
  MessagesSquare,
  RefreshCw,
  Search,
  Settings,
  ShieldCheck,
  Sparkles,
  SquareCheckBig,
  Upload,
} from 'lucide-react';

import { useState } from 'react';
import { Link } from 'react-router';

import { Button, Card, State } from '../../shared/ui/primitives';
import { documentApi } from './document-api';
import { filterDocuments, statuses, statusLabels } from './document-model';
import type { DocumentSort, DocumentStatus } from './document-model';
import { DocumentCollection, LoadState } from './document-ui';
import { useDocumentResource } from './document-resource';
import { UploadPanel } from './upload-panel';


// ==========================================
// DASHBOARD QUICK ACTIONS
// ==========================================

const quickActions = [
  {
    title: 'Manage documents',
    description:
      'Browse, upload and organize your PDF documents.',
    to: '/documents',
    Icon: Files,
  },
  {
    title: 'Find conversations',
    description:
      'Continue exploring your documents with local AI.',
    to: '/conversations',
    Icon: MessagesSquare,
  },
  {
    title: 'Account settings',
    description:
      'Manage your profile, security and preferences.',
    to: '/settings',
    Icon: Settings,
  },
];


// ==========================================
// DASHBOARD ONBOARDING
// ==========================================

const onboardingSteps = [
  {
    number: '01',
    title: 'Upload a PDF',
    description:
      'Add a digital or scanned document.',
    Icon: Upload,
  },
  {
    number: '02',
    title: 'Process and index',
    description:
      'Extract text and prepare searchable evidence.',
    Icon: FileSearch,
  },
  {
    number: '03',
    title: 'Start a conversation',
    description:
      'Ask questions and explore source-backed answers.',
    Icon: MessagesSquare,
  },
];


// ==========================================
// WORKSPACE DASHBOARD
// ==========================================

export function Dashboard() {
  const profile = useDocumentResource(
    documentApi.profile,
  );

  const library = useDocumentResource(
    documentApi.list,
  );

  const items = library.data;

  const firstName = profile.data
    ?.trim()
    .split(/\s+/)[0];

  const processedCount =
    items?.filter(
      (item) => item.status === 'processed',
    ).length ?? 0;

  const reviewCount =
    items?.filter(
      (item) => item.requires_review,
    ).length ?? 0;

  return (
    <div className="page dashboard-page">

      {/* Workspace introduction */}

      <div className="document-welcome dashboard-hero">
        <div className="dashboard-hero-content">

          <div className="dashboard-eyebrow">
            <Sparkles
              size={16}
              aria-hidden="true"
            />
            Your document intelligence workspace
          </div>

          <h1>
            Welcome{firstName ? `, ${firstName}` : ''}
          </h1>

          <p>
            Organize your documents, discover useful
            insights and find answers with your private
            AI assistant.
          </p>

        </div>

        <Link
          to="/documents#upload"
          className="button button--primary"
        >
          <Upload
            size={17}
            aria-hidden="true"
          />
          Upload PDFs
        </Link>
      </div>

      {/* Workspace statistics */}

      {!items ? (
        <LoadState
          error={library.error}
          reload={library.reload}
          label="Loading your workspace"
        />
      ) : (
        <>
          <div className="document-stats">

            <Card>
              <span className="tile-icon">
                <Files
                  size={21}
                  aria-hidden="true"
                />
              </span>
              <p>Total documents</p>
              <strong>{items.length}</strong>
            </Card>

            <Card>
              <span className="tile-icon">
                <SquareCheckBig
                  size={21}
                  aria-hidden="true"
                />
              </span>
              <p>Processed</p>
              <strong>{processedCount}</strong>
            </Card>

            <Card>
              <span className="tile-icon">
                <FileSearch
                  size={21}
                  aria-hidden="true"
                />
              </span>
              <p>Review required</p>
              <strong>{reviewCount}</strong>
            </Card>

          </div>

          {/* Recent document library */}

          <Card className="document-section dashboard-recent">

            <div className="document-section-head">
              <h2>Recent documents</h2>

              <Link
                className="text-link"
                to="/documents"
              >
                View library
                <ArrowRight
                  size={15}
                  aria-hidden="true"
                />
              </Link>
            </div>

            {items.length ? (
              <DocumentCollection
                items={filterDocuments(
                  items,
                  '',
                  'all',
                  'newest',
                ).slice(0, 5)}
              />
            ) : (
              <State
                title="Your workspace is ready"
                icon={<Files size={22} />}
                action={
                  <Link
                    className="button button--primary"
                    to="/documents#upload"
                  >
                    Upload your first PDF
                  </Link>
                }
              >
                Add your first document to start
                exploring DocuFlow AI.
              </State>
            )}

          </Card>

          {/* New-user onboarding */}

          {items.length === 0 && (
            <section
              className="dashboard-section"
              aria-labelledby="dashboard-onboarding"
            >
              <h2
                id="dashboard-onboarding"
                className="section-heading"
              >
                Getting started
              </h2>

              <div className="dashboard-action-grid">
                {onboardingSteps.map(
                  ({
                    number,
                    title,
                    description,
                    Icon,
                  }) => (
                    <Card
                      key={number}
                      className="dashboard-action-card"
                    >
                      <div className="tile-icon">
                        <Icon
                          size={21}
                          aria-hidden="true"
                        />
                      </div>

                      <span className="dashboard-step">
                        STEP {number}
                      </span>

                      <h3>{title}</h3>
                      <p>{description}</p>
                    </Card>
                  ),
                )}
              </div>
            </section>
          )}
        </>
      )}

      {/* Quick workspace actions */}

      <section
        className="dashboard-section"
        aria-labelledby="dashboard-actions"
      >
        <h2
          id="dashboard-actions"
          className="section-heading"
        >
          Quick actions
        </h2>

        <div className="dashboard-action-grid">

          {quickActions.map(
            ({ title, description, to, Icon }) => (
              <Card
                key={to}
                className="dashboard-action-card"
              >
                <div className="tile-icon">
                  <Icon
                    size={21}
                    aria-hidden="true"
                  />
                </div>

                <h3>{title}</h3>

                <p>{description}</p>

                <Link
                  to={to}
                  className="text-link dashboard-action-link"
                  aria-label={title}
                >
                  Open
                  <ArrowRight
                    size={16}
                    aria-hidden="true"
                  />
                </Link>
              </Card>
            ),
          )}

        </div>
      </section>

      {/* Local-first privacy information */}

      <div className="dashboard-privacy">
        <div className="tile-icon">
          <ShieldCheck
            size={23}
            aria-hidden="true"
          />
        </div>

        <div>
          <h3>Private by design</h3>
          <p>
            Your document processing and AI conversations
            run within your local DocuFlow environment.
          </p>
        </div>
      </div>

    </div>
  );
}


// ==========================================
// DOCUMENT LIBRARY
// ==========================================

export function DocumentLibrary() {
  const library = useDocumentResource(
    documentApi.list,
  );

  const [query, setQuery] = useState('');

  const [filter, setFilter] =
    useState<DocumentStatus | 'all'>('all');

  const [sort, setSort] =
    useState<DocumentSort>('newest');

  const [view, setView] =
    useState<'list' | 'grid'>('list');

  const results = filterDocuments(
    library.data ?? [],
    query,
    filter,
    sort,
  );

  return (
    <div className="page">
      <div className="page-heading">
        <h1>Documents</h1>

        <p>
          Upload, organize, and process the PDFs
          in your workspace.
        </p>
      </div>

      <UploadPanel
        onComplete={library.reload}
      />

      <Card
        className="document-section"
        aria-labelledby="library-heading"
      >
        <div className="document-section-head">
          <h2 id="library-heading">
            Your library
          </h2>

          <Button
            variant="ghost"
            onClick={library.reload}
          >
            <RefreshCw
              size={16}
              aria-hidden="true"
            />
            Refresh
          </Button>
        </div>

        <div className="document-filters">

          <label className="document-search">
            <Search
              size={16}
              aria-hidden="true"
            />

            <input
              type="search"
              aria-label="Search document names"
              placeholder="Search document names"
              value={query}
              onChange={(event) =>
                setQuery(event.target.value)
              }
            />
          </label>

          <select
            aria-label="Filter by processing status"
            value={filter}
            onChange={(event) =>
              setFilter(
                event.target.value as
                  | DocumentStatus
                  | 'all',
              )
            }
          >
            <option value="all">
              All statuses
            </option>

            {statuses.map((status) => (
              <option
                key={status}
                value={status}
              >
                {statusLabels[status]}
              </option>
            ))}
          </select>

          <select
            aria-label="Sort documents"
            value={sort}
            onChange={(event) =>
              setSort(
                event.target.value as DocumentSort,
              )
            }
          >
            <option value="newest">
              Newest first
            </option>

            <option value="oldest">
              Oldest first
            </option>

            <option value="name">
              Name A–Z
            </option>

            <option value="size">
              Largest first
            </option>
          </select>

          <div
            className="document-view-buttons"
            aria-label="Library layout"
          >
            <Button
              className="icon-button"
              aria-label="List view"
              aria-pressed={view === 'list'}
              onClick={() => setView('list')}
            >
              <List
                size={17}
                aria-hidden="true"
              />
            </Button>

            <Button
              className="icon-button"
              aria-label="Grid view"
              aria-pressed={view === 'grid'}
              onClick={() => setView('grid')}
            >
              <LayoutGrid
                size={17}
                aria-hidden="true"
              />
            </Button>
          </div>

        </div>

        {!library.data ? (
          <LoadState
            error={library.error}
            reload={library.reload}
            label="Loading documents"
          />
        ) : (
          <>
            <p
              className="document-count"
              role="status"
            >
              {results.length}{' '}
              {results.length === 1
                ? 'document'
                : 'documents'}
            </p>

            {results.length ? (
              <DocumentCollection
                items={results}
                view={view}
              />
            ) : (
              <State
                icon={<FileText size={22} />}
                title={
                  library.data.length
                    ? 'No matching documents'
                    : 'No documents yet'
                }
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
                    <a
                      className="text-link"
                      href="#upload"
                    >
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
