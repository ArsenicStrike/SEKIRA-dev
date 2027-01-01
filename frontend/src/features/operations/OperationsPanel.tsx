/**
 * Operations panel aggregator for a mission (issue #35): scope, approvals,
 * budget, guidance, and kill switch. Panels are also exported individually
 * for focused route screens/tests.
 */
import { useCallback, useState } from "react";

import { createApiClient, type ApiClient } from "@/shared/api/client";
import type { MissionStatus } from "@/shared/contracts/generated";
import { ApprovalsPanel } from "@/features/approvals/ApprovalsPanel";
import { ScopePanel } from "@/features/approvals/ScopePanel";

import { BudgetPanel } from "./BudgetPanel";
import { GuidancePanel } from "./GuidancePanel";
import { KillSwitchPanel } from "./KillSwitchPanel";

const defaultClient = createApiClient();

interface Props {
  missionId: string;
  missionName?: string | undefined;
  status: MissionStatus;
  client?: ApiClient | undefined;
  refreshKey?: number;
  cleanupStatus?: string | null | undefined;
  onUpdated?: () => void;
}

export function OperationsPanel({
  missionId,
  missionName,
  status,
  client = defaultClient,
  refreshKey = 0,
  cleanupStatus,
  onUpdated,
}: Props) {
  const [localRefresh, setLocalRefresh] = useState(0);
  const handleUpdated = useCallback(() => {
    setLocalRefresh((n) => n + 1);
    onUpdated?.();
  }, [onUpdated]);
  const key = refreshKey + localRefresh;

  return (
    <section aria-label="Operations" data-testid="operations-panel" style={{ display: "grid", gap: "1rem" }}>
      <h2 style={{ color: "var(--sekira-light-2)" }}>Operations</h2>
      <KillSwitchPanel
        client={client}
        missionId={missionId}
        missionName={missionName}
        status={status}
        cleanupStatus={cleanupStatus}
        onUpdated={handleUpdated}
      />
      <ApprovalsPanel
        client={client}
        missionId={missionId}
        refreshKey={key}
        onUpdated={handleUpdated}
      />
      <ScopePanel
        client={client}
        missionId={missionId}
        refreshKey={key}
        onUpdated={handleUpdated}
      />
      <BudgetPanel client={client} missionId={missionId} refreshKey={key} />
      <GuidancePanel
        client={client}
        missionId={missionId}
        refreshKey={key}
        onUpdated={handleUpdated}
      />
    </section>
  );
}
