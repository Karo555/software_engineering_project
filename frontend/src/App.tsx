import { Link, Navigate, Route, Routes } from "react-router-dom";
import { AppLayout } from "./components/AppLayout";
import { NotesPage, GraphPage, ChatPage, NewNotePage } from "./pages/WorkspacePages";

export function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<Navigate to="/notes" replace />} />
        <Route path="notes" element={<NotesPage />} />
        <Route path="notes/new" element={<NewNotePage />} />
        <Route path="graph" element={<GraphPage />} />
        <Route path="chat" element={<ChatPage />} />
        <Route
          path="*"
          element={
            <section>
              <h1>Page not found</h1>
              <p>This page does not exist.</p>
              <Link className="text-link" to="/notes">
                Back to your notes
              </Link>
            </section>
          }
        />
      </Route>
    </Routes>
  );
}
