import { Navigate, createBrowserRouter } from "react-router-dom";

import { AppShell } from "@/app/layout/AppShell";
import { Placeholder } from "@/app/pages/Placeholder";
import { MissionControlPage } from "@/features/mission/MissionControlPage";
import { MissionListPage } from "@/features/mission/MissionListPage";

export const routes = createBrowserRouter([
  {
    element: <AppShell />,
    children: [
      { index: true, element: <Navigate to="/missions" replace /> },
      { path: "/missions", element: <MissionListPage /> },
      // ponytail: `/missions/new` resolves to the create form (PR #83 wires it
      // fully); until then it lands on MissionControlPage which shows the form
      // when no missionId param is present.
      { path: "/missions/new", element: <MissionControlPage /> },
      { path: "/missions/:missionId", element: <MissionControlPage /> },
      { path: "/graph", element: <Placeholder title="Living Attack Graph" /> },
      { path: "/sessions", element: <Placeholder title="Terminal & Sessions" /> },
      { path: "/explorer", element: <Placeholder title="Data Explorer & Lineage" /> },
      { path: "/findings", element: <Placeholder title="Findings & Evidence" /> },
    ],
  },
]);
