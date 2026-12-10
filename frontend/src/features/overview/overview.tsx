
import {
  ArrowRight,
  FileText,
  FileSearch,
  Languages,
  LockKeyhole,
  MessagesSquare,
  ShieldCheck,
  Sparkles,
  Upload,
  ScanText,
  BookOpen,
} from 'lucide-react';

import { Link } from 'react-router';
import { BackendStatus } from '../status/backend-status';
import { Card } from '../../shared/ui/primitives';

const features = [
  {
    title: 'Intelligent document analysis',
    description:
      'Extract useful information from invoices, receipts and PDF documents without manually searching every page.',
    Icon: FileSearch,
  },
  {
    title: 'Multilingual OCR',
    description:
      'Extract text from scanned PDFs using English, Hindi and Marathi OCR language models.',
    Icon: Languages,
  },
  {
    title: 'Chat with your documents',
    description:
      'Ask questions, generate summaries and explore document information using a local AI model.',
    Icon: MessagesSquare,
  },
  {
    title: 'Source-backed answers',
    description:
      'Review page-level citations and navigate directly to the supporting document evidence.',
    Icon: BookOpen,
  },
  {
    title: 'Private by design',
    description:
      'Process documents and generate AI responses locally without sending document content to external AI providers.',
    Icon: LockKeyhole,
  },
  {
    title: 'Your personal workspace',
    description:
      'Organize documents, revisit conversations and manage your account preferences in one place.',
    Icon: FileText,
  },
];

const workflow = [
  {
    number: '01',
    title: 'Upload',
    description:
      'Add a digital or scanned PDF to your document library.',
    Icon: Upload,
  },
  {
    number: '02',
    title: 'Process',
    description:
      'Extract text and build a searchable document index.',
    Icon: ScanText,
  },
  {
    number: '03',
    title: 'Ask',
    description:
      'Start a conversation and explore answers with citations.',
    Icon: MessagesSquare,
  },
];

export function Overview() {
  return (
    <div className="page landing-page">

      <div className="page-heading">
        <h1>Welcome to DocuFlow AI</h1>
        <p>Your private document intelligence workspace.</p>
      </div>

      {/* Product introduction */}

      <div className="overview-grid">
        <section
          className="hero"
          aria-labelledby="welcome-title"
        >
          <div className="hero-content">

            <div className="hero-tag">
              <ShieldCheck
                size={16}
                aria-hidden="true"
              />
              Local AI. Private documents.
            </div>

            <h2 id="welcome-title">
              Your documents.
              <br />
              Understood.
            </h2>

            <p>
              Turn complex PDFs and scanned documents
              into useful insights. Extract information,
              ask questions and find answers backed
              by your documents.
            </p>

            <div className="landing-hero-actions">
              <Link
                to="/register"
                className="button button--primary"
              >
                Get started
                <ArrowRight
                  size={17}
                  aria-hidden="true"
                />
              </Link>

              <Link
                to="/sign-in"
                className="button button--secondary"
              >
                Sign in
              </Link>
            </div>
          </div>

          <div
            className="document-art"
            aria-hidden="true"
          >
            <div className="art-back" />

            <div className="art-front">
              <FileText size={29} />
              <i />
              <i />
              <i />
            </div>

            <span className="art-spark">
              <Sparkles size={21} />
            </span>
          </div>
        </section>

        <BackendStatus />
      </div>

      {/* Product capabilities */}

      <section
        className="landing-section"
        aria-labelledby="features-title"
      >
        <h2
          id="features-title"
          className="section-heading"
        >
          Everything you need to understand your documents
        </h2>

        <p className="landing-section-description">
          From scanned pages to meaningful answers,
          all within one local-first workspace.
        </p>

        <div className="quick-grid landing-features">
          {features.map(({ title, description, Icon }) => (
            <Card
              key={title}
              className="quick-card"
            >
              <div className="tile-icon">
                <Icon
                  size={21}
                  aria-hidden="true"
                />
              </div>

              <h3>{title}</h3>
              <p>{description}</p>
            </Card>
          ))}
        </div>
      </section>

      {/* Getting started workflow */}

      <section
        className="landing-section"
        aria-labelledby="workflow-title"
      >
        <h2
          id="workflow-title"
          className="section-heading"
        >
          How it works
        </h2>

        <p className="landing-section-description">
          From a PDF to an AI conversation in three steps.
        </p>

        <div className="quick-grid landing-workflow">
          {workflow.map(
            ({ number, title, description, Icon }) => (
              <Card
                key={number}
                className="quick-card"
              >
                <div className="tile-icon">
                  <Icon
                    size={21}
                    aria-hidden="true"
                  />
                </div>

                <span className="landing-step-number">
                  STEP {number}
                </span>

                <h3>{title}</h3>
                <p>{description}</p>
              </Card>
            ),
          )}
        </div>
      </section>

      {/* Final call to action */}

      <Card className="landing-cta">
        <div className="tile-icon">
          <Sparkles
            size={23}
            aria-hidden="true"
          />
        </div>

        <h2>Make your documents work for you.</h2>

        <p>
          Create your account and start exploring
          your documents with DocuFlow AI.
        </p>

        <Link
          to="/register"
          className="button button--primary"
        >
          Create your account
          <ArrowRight
            size={17}
            aria-hidden="true"
          />
        </Link>
      </Card>

      <footer className="landing-footer">
        <span>DocuFlow AI</span>
        <span>Built for private document intelligence.</span>
      </footer>

    </div>
  );
}
