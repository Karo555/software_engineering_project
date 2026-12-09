import { Navigate, useRoutes } from "react-router-dom";
import { AppLayout } from "./components/AppLayout";
import { workspaceRoutes } from "./workspaceRoutes";

export function App() {
  return useRoutes([
    // Mount the layout only after the initial redirect, preserving the first Tab stop.
    { path: "/", element: <Navigate to="/notes" replace /> },
    { element: <AppLayout />, children: workspaceRoutes },
  ]);
}
