import { Navigate, createBrowserRouter } from "react-router-dom";

import { AppShell } from "@/app/layout/AppShell";
import { Placeholder } from "@/app/pages/Placeholder";
import MissionControlPage from "@/features/mission/MissionControlPage";
import MissionListPage from "@/features/mission/MissionListPage";

export const routes = createBrowserRouter([
  {
    element: <AppShell />,
    children: [
      { index: true, element: <Navigate to="/missions" replace /> },
      { path: "/missions", element: <MissionListPage /> },
      { path: "/missions/:missionId", element: <MissionControlPage /> },
      { path: "/graph", element: <Placeholder title="Living Attack Graph" /> },
      { path: "/sessions", element: <Placeholder title="Terminal & Sessions" /> },
      { path: "/explorer", element: <Placeholder title="Data Explorer & Lineage" /> },
      { path: "/findings", element: <Placeholder title="Findings & Evidence" /> },
    ],
  },
]);
