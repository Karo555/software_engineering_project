import { Link } from "react-router-dom";
import { NotesPage, GraphPage, ChatPage, NewNotePage } from "./pages/WorkspacePages";

// One source for route matching, accessible titles and the selected sidebar section.
export const workspaceRoutes = [
  { path: "/notes", element: <NotesPage />, handle: { title: "Notes", section: "/notes" } },
  {
    path: "/notes/new",
    element: <NewNotePage />,
    handle: { title: "New note", section: "/notes" },
  },
  {
    path: "/graph",
    element: <GraphPage />,
    handle: { title: "Knowledge graph", section: "/graph" },
  },
  { path: "/chat", element: <ChatPage />, handle: { title: "Ask your notes", section: "/chat" } },
  {
    path: "*",
    handle: { title: "Page not found", section: null },
    element: (
      <section>
        <h1>Page not found</h1>
        <p>This page does not exist.</p>
        <Link className="text-link" to="/notes">
          Back to your notes
        </Link>
      </section>
    ),
  },
];
