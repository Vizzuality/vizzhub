import { lazy } from 'react';

export interface WidgetProps {
  readonly nodeId: string;
  readonly isEditor: boolean;
}

const KpiDashboard = lazy(() => import('./KpiDashboard'));
const SbomPolicyExceptions = lazy(() => import('./SbomPolicyExceptions'));
const AssetInventory = lazy(() => import('./AssetInventory'));

export const WIDGET_REGISTRY: Record<string, React.ComponentType<WidgetProps>> = {
  kpis: KpiDashboard,
  kpi_dashboard: KpiDashboard,
  sbom_policy_exceptions: SbomPolicyExceptions,
  asset_inventory: AssetInventory,
};
