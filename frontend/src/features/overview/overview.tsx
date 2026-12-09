import { FileText, Layers3, LockKeyhole, PanelsTopLeft, ShieldCheck, Sparkles } from 'lucide-react';
import { Link } from 'react-router';
import { BackendStatus } from '../status/backend-status';
import { Card } from '../../shared/ui/primitives';

export function Overview() {
  return (
    <div className="page">
      <div className="page-heading">
        <h1>Workspace overview</h1>
        <p>Get oriented and check your local services.</p>
      </div>
      <div className="overview-grid">
        <section className="hero" aria-labelledby="welcome-title">
          <div className="hero-content">
            <div className="hero-tag">
              <ShieldCheck size={16} aria-hidden="true" /> Local workspace
            </div>
            <h2 id="welcome-title">
              Your documents.
              <br />
              Your workspace.
            </h2>
            <p>Check your connection and explore the interface for DocuFlow AI.</p>
            <Link to="/components" className="button button--primary">
              <Layers3 size={17} aria-hidden="true" /> Explore components
            </Link>
          </div>
          <div className="document-art" aria-hidden="true">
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
      <h2 className="section-heading">Explore the foundation</h2>
      <div className="quick-grid">
        <Card className="quick-card">
          <div className="tile-icon">
            <PanelsTopLeft size={19} aria-hidden="true" />
          </div>
          <h3>Component library</h3>
          <p>Preview controls, feedback states and overlays in both themes.</p>
          <Link to="/components" className="text-link">
            View components
          </Link>
        </Card>
        <Card className="quick-card">
          <div className="tile-icon">
            <LockKeyhole size={19} aria-hidden="true" />
          </div>
          <h3>Session access</h3>
          <p>Check whether this browser has a session for the protected area.</p>
          <Link to="/workspace" className="text-link">
            Check session
          </Link>
        </Card>
      </div>
    </div>
  );
}
