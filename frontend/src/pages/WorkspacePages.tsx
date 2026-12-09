import { Link } from "react-router-dom";
import { Icon } from "../components/Icon";

export function NotesPage() {
  return (
    <section>
      <h1>Your notes</h1>
      <p className="page-description">Capture a thought. Discover the connections.</p>
      <div className="intro-banner">
        <Icon name="graph" />
        <div>
          <h2>Ideas worth connecting</h2>
          <p>Your notes and their connections will live here.</p>
        </div>
        <Link className="text-link" to="/graph">
          Explore your graph <span aria-hidden="true">→</span>
        </Link>
      </div>
      <h2 className="section-label">All notes</h2>
      <div className="empty-panel">
        <Icon name="notes" />
        <h2>A space for your thoughts</h2>
        <p>The notes collection is not available yet.</p>
        <Link className="text-link" to="/notes/new">
          Open the note workspace <span aria-hidden="true">→</span>
        </Link>
      </div>
    </section>
  );
}
export function NewNotePage() {
  return (
    <section>
      <Link className="text-link" to="/notes">
        ← All notes
      </Link>
      <h1 className="editor-title">New note</h1>
      <p className="page-description">Give your ideas a place to grow.</p>
      <div className="empty-panel">
        <Icon name="notes" />
        <h2>Your next thought starts here</h2>
        <p>The note editor is not available yet.</p>
      </div>
    </section>
  );
}
export function GraphPage() {
  return (
    <section>
      <h1>Your knowledge graph</h1>
      <p className="page-description">See how individual ideas become a bigger picture.</p>
      <div className="graph-layout">
        <div className="graph-canvas empty-panel">
          <Icon name="graph" />
          <h2>Make room for connections</h2>
          <p>The interactive graph is not available yet.</p>
          <Link className="text-link" to="/notes">
            Browse your notes →
          </Link>
        </div>
        <aside className="detail-panel" aria-labelledby="note-preview">
          <h2 id="note-preview">Note preview</h2>
          <p>Connected notes will appear here when the graph is available.</p>
        </aside>
      </div>
    </section>
  );
}
export function ChatPage() {
  return (
    <section>
      <h1>Ask your notes</h1>
      <p className="page-description">Find answers in what you already know.</p>
      <div className="chat-layout">
        <aside className="conversation-panel" aria-labelledby="conversations">
          <h2 id="conversations">Your conversations</h2>
          <p>No conversations to show.</p>
        </aside>
        <div className="empty-panel">
          <Icon name="chat" />
          <h2>A conversation with your ideas</h2>
          <p>The assistant is not available yet.</p>
          <Link className="text-link" to="/notes">
            Return to your notes →
          </Link>
        </div>
      </div>
    </section>
  );
}
