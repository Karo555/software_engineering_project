import { Link, Route, Routes } from "react-router-dom";

export function App() {
  return (
    <Routes>
      <Route
        path="/"
        element={
          <main className="p-8">
            <h1 className="text-3xl font-semibold">Nodebook</h1>
            <p>Your private space for connected notes.</p>
          </main>
        }
      />
      <Route
        path="*"
        element={
          <main className="p-8">
            <h1>Page not found</h1>
            <Link to="/">Back to Nodebook</Link>
          </main>
        }
      />
    </Routes>
  );
}
