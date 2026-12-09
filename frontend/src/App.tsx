import { Routes, Route, Navigate, useParams, useLocation } from 'react-router-dom';
import * as Sentry from '@sentry/react';
import { AuthProvider } from './core/contexts/AuthContext';
import { ProtectedRoute } from './core/components/ProtectedRoute';
import { PermissionRoute, Action } from './core/permissions';
import { AppLayout } from './core/components/layout/AppLayout';
import ProjectsHubLayout from './core/components/layout/ProjectsHubLayout';
import CoreProjects from './core/pages/Projects';
import ProjectFormPage from './core/pages/ProjectForm';
import ScorecardProjects from './modules/scorecard/pages/Projects';
import ProjectDetail from './modules/scorecard/pages/ProjectDetail';
import GlobalDashboard from './modules/scorecard/pages/GlobalDashboard';
import Admin from './core/pages/Admin';
import IsoPage from './modules/iso/pages/ISO';
import ISOSnapshots from './modules/iso/pages/ISOSnapshots';
import ISOSnapshotDetail from './modules/iso/pages/ISOSnapshotDetail';
import { LoginPage } from './core/pages/LoginPage';
import TrackerLayout from './modules/tracker/components/TrackerLayout';
import ReportingPeriods from './modules/tracker/pages/ReportingPeriods';
import PeriodDetail from './modules/tracker/pages/PeriodDetail';
import MyReport from './modules/tracker/pages/MyReport';
import MyReportHistory from './modules/tracker/pages/MyReportHistory';
import HowToReport from './modules/tracker/pages/HowToReport';
import ProjectTrackerDetail from './modules/tracker/pages/ProjectTrackerDetail';
import AdminInvoices from './modules/tracker/pages/AdminInvoices';
import InvoiceDetail from './modules/tracker/pages/InvoiceDetail';
import Moods from './modules/tracker/pages/Moods';
import ConfigurationTab from './modules/scorecard/components/Settings/ConfigurationTab';
import IntegrationsTab from './modules/scorecard/components/Settings/IntegrationsTab';
import AdminNotificationsLayout from './core/components/NotificationsAdmin/AdminNotificationsLayout';
import AlertLogTab from './core/components/NotificationsAdmin/AlertLogTab';
import SilencesTab from './core/components/NotificationsAdmin/SilencesTab';
import AlertConfigTab from './core/components/NotificationsAdmin/AlertConfigTab';
import StatisticsTab from './core/components/NotificationsAdmin/StatisticsTab';
import CustomNotificationTab from './core/components/NotificationsAdmin/CustomNotificationTab';
import { AssetsContent } from './core/components/Admin/AssetsContent';
import CommandsContent from './core/components/Admin/CommandsContent';
import JobsContent from './core/components/Admin/JobsContent';
import { UsersContent } from './core/components/Admin/UsersContent';
import { RatesContent } from './core/components/Admin/RatesContent';
import UserDetail from './core/pages/UserDetail';
import Landing from './core/pages/Landing';
import CapacityInsights from './modules/capacity/pages/Insights';
import CapacityAllocation from './modules/capacity/pages/Allocation';
import CapacityPlanner from './modules/capacity/pages/Planner';
import Playbook from './modules/playbook/pages/Playbook';
import Events from './modules/events/pages/Events';
import EventsDashboard from './modules/events/pages/EventsDashboard';
import EventDetail from './modules/events/pages/EventDetail';
import ProjectSbom from './modules/sbom/pages/ProjectSbom';
import SbomPage from './modules/sbom/pages/SbomPage';
import SbomSearch from './modules/sbom/pages/SbomSearch';
import SbomCoverage from './modules/sbom/pages/SbomCoverage';
import ComplianceCandidates from './modules/sbom/pages/compliance/ComplianceCandidates';
import ComplianceFindings from './modules/sbom/pages/compliance/ComplianceFindings';
import ComplianceHistory from './modules/sbom/pages/compliance/ComplianceHistory';
import ComplianceRules from './modules/sbom/pages/compliance/ComplianceRules';
import PolicyRedirect from './modules/sbom/pages/compliance/PolicyRedirect';
import SbomCompliance from './modules/sbom/pages/compliance/SbomCompliance';
import DevstackCatalog from './modules/devstack/pages/Catalog';
import EntryDetail from './modules/devstack/pages/EntryDetail';
import IsoDocs from './modules/iso-docs/pages/IsoDocs';
import IsoNotesAdmin from './modules/iso-docs/pages/IsoNotesAdmin';
import { Periods as AccrualPeriods } from './modules/accrual/pages/Periods';
import { Accrual, AccrualSheet } from './modules/accrual/pages/Accrual';
import { AccrualDashboard } from './modules/accrual/pages/Dashboard';
import PortfolioClients from './modules/portfolio/pages/PortfolioClients';
import ProjectPortfolio from './modules/portfolio/pages/ProjectPortfolio';
import PortfolioDashboard from './modules/portfolio/pages/PortfolioDashboard';
import PortfolioPrograms from './modules/portfolio/pages/PortfolioPrograms';
import ProgramDetail from './modules/portfolio/pages/ProgramDetail';
import NotFound from './core/pages/NotFound';
import ProjectHubLayout from './core/pages/ProjectHub';
import ProjectClosureDocument from './core/pages/ProjectClosureDocument';

const SentryRoutes = Sentry.withSentryReactRouterV6Routing(Routes);

function LegacyScorecardRedirect(): JSX.Element {
  const { id } = useParams();
  const { search } = useLocation();
  return <Navigate to={`/projects/${id}/scorecard${search}`} replace />;
}

function LegacyTrackerRedirect(): JSX.Element {
  const { projectId } = useParams();
  const { search } = useLocation();
  return <Navigate to={`/projects/${projectId}/tracker${search}`} replace />;
}

function LegacyPortfolioProgramRedirect(): JSX.Element {
  const { programId } = useParams();
  return <Navigate to={`/portfolio/programs/${programId}`} replace />;
}

const BYPASS_AUTH =
  import.meta.env.VITE_BYPASS_AUTH === 'true' && !import.meta.env.PROD;

if (BYPASS_AUTH) {
  // eslint-disable-next-line no-console
  console.warn(
    '[auth] VITE_BYPASS_AUTH is enabled — all routes render without permission gates. ' +
      'This must never be true in a production build.',
  );
}

function AdminTrackerRoutes(): JSX.Element {
  return (
    <Route path="tracker" element={<TrackerLayout />}>
      <Route path="periods" element={<ReportingPeriods />} />
      <Route path="periods/:periodId" element={<PeriodDetail />} />
      <Route path="invoices" element={<AdminInvoices />} />
      <Route path="invoices/:invoiceId" element={<InvoiceDetail />} />
      <Route path="moods" element={<Moods />} />
      <Route path="rates" element={<RatesContent />} />
    </Route>
  );
}

function AdminCoreRoutes(): JSX.Element {
  return (
    <>
      <Route path="scorecard-parameters" element={<ConfigurationTab />} />
      <Route path="integrations" element={<IntegrationsTab />} />
      <Route path="notifications" element={<AdminNotificationsLayout />}>
        <Route path="log" element={<AlertLogTab />} />
        <Route path="silences" element={<SilencesTab />} />
        <Route path="config" element={<AlertConfigTab />} />
        <Route path="stats" element={<StatisticsTab />} />
        <Route path="custom" element={<CustomNotificationTab />} />
      </Route>
      <Route path="iso/notes" element={<IsoNotesAdmin />} />
      <Route path="assets" element={<AssetsContent />} />
      <Route path="jobs" element={<JobsContent />} />
      <Route path="commands" element={<CommandsContent />} />
      <Route path="users" element={<UsersContent />} />
      <Route path="users/:userId" element={<UserDetail />} />
      <Route element={<PermissionRoute require={Action.ACCRUAL_VIEW} />}>
        <Route path="accrual" element={<Accrual />} />
        <Route path="accrual/dashboard" element={<AccrualDashboard />} />
      </Route>
      <Route element={<PermissionRoute require={Action.ACCRUAL_PERIOD_MANAGE} />}>
        <Route path="accrual/periods" element={<AccrualPeriods />} />
      </Route>
    </>
  );
}

// Full-window accrual grid (no sidebar): same gates as /admin/accrual.
function AccrualSheetRoute(): JSX.Element {
  return (
    <Route element={<PermissionRoute require={Action.ADMIN_USERS} />}>
      <Route element={<PermissionRoute require={Action.ACCRUAL_VIEW} />}>
        <Route path="/admin/accrual/sheet" element={<AccrualSheet />} />
      </Route>
    </Route>
  );
}

function AppRoutes(): JSX.Element {
  if (BYPASS_AUTH) {
    return (
      <SentryRoutes>
        {AccrualSheetRoute()}
        <Route element={<AppLayout />}>
          <Route path="/" element={<Landing />} />
          <Route element={<ProjectsHubLayout />}>
            <Route path="/projects" element={<CoreProjects />} />
            <Route path="/scorecard" element={<ScorecardProjects />} />
            <Route path="/scorecard/global" element={<GlobalDashboard />} />
            <Route path="/portfolio" element={<PortfolioPrograms />} />
            <Route path="/portfolio/programs/:programId" element={<ProgramDetail />} />
          </Route>
          <Route path="/admin/portfolio/clients" element={<PortfolioClients />} />
          <Route path="/admin/portfolio/dashboard" element={<PortfolioDashboard />} />
          <Route path="/admin/portfolio" element={<Navigate to="/portfolio" replace />} />
          <Route
            path="/admin/portfolio/programs/:programId"
            element={<LegacyPortfolioProgramRedirect />}
          />
          <Route element={<PermissionRoute require={Action.PROJECTS_MANAGE} />}>
            <Route path="/projects/new" element={<ProjectFormPage />} />
          </Route>
          <Route
            element={
              <PermissionRoute requireAny={[Action.PROJECTS_EDIT, Action.PROJECTS_MANAGE]} />
            }
          >
            <Route path="/projects/:id/edit" element={<ProjectFormPage />} />
          </Route>
          <Route path="/projects/:id" element={<ProjectHubLayout />}>
            <Route index element={<Navigate to="tracker" replace />} />
            <Route path="overview" element={<Navigate to="../tracker" replace />} />
            <Route element={<PermissionRoute require={Action.SCORECARD_VIEW} />}>
              <Route path="scorecard" element={<ProjectDetail />} />
            </Route>
            <Route element={<PermissionRoute require={Action.TRACKER_VIEW} />}>
              <Route path="tracker" element={<ProjectTrackerDetail />} />
            </Route>
            <Route element={<PermissionRoute require={Action.PORTFOLIO_VIEW} />}>
              <Route path="portfolio" element={<ProjectPortfolio />} />
            </Route>
            <Route element={<PermissionRoute require={Action.SBOM_VIEW} />}>
              <Route path="sbom" element={<ProjectSbom />} />
            </Route>
            <Route element={<PermissionRoute require={Action.TRACKER_MANAGE} />}>
              <Route path="closure" element={<ProjectClosureDocument />} />
            </Route>
          </Route>
          <Route path="/scorecard/:id" element={<LegacyScorecardRedirect />} />
          <Route path="/admin" element={<Admin />}>
            {AdminCoreRoutes()}
            {AdminTrackerRoutes()}
          </Route>
          <Route path="/iso" element={<IsoPage />}>
            <Route path="snapshots" element={<ISOSnapshots />} />
            <Route path="snapshots/:id" element={<ISOSnapshotDetail />} />
          </Route>
          <Route path="/tracker/my-report" element={<MyReport />} />
          <Route path="/tracker/my-report/:periodId" element={<MyReport />} />
          <Route path="/tracker/my-reports" element={<MyReportHistory />} />
          <Route path="/tracker/how-to-report" element={<HowToReport />} />
          <Route path="/tracker/projects/:projectId" element={<LegacyTrackerRedirect />} />
          <Route path="/tracker/invoices/:invoiceId" element={<InvoiceDetail />} />
          <Route path="/capacity/insights" element={<CapacityInsights />} />
          <Route path="/capacity/allocation" element={<CapacityAllocation />} />
          <Route path="/capacity/planner" element={<CapacityPlanner />} />
          <Route path="/playbook" element={<Playbook />} />
          <Route path="/events" element={<Events />} />
          <Route path="/events/dashboard" element={<EventsDashboard />} />
          <Route path="/events/:id" element={<EventDetail />} />
          <Route path="/devstack" element={<DevstackCatalog />} />
          <Route path="/devstack/:id" element={<EntryDetail />} />
          <Route path="/sbom" element={<SbomPage />}>
            <Route index element={<SbomSearch />} />
            <Route path="coverage" element={<SbomCoverage />} />
            <Route path="compliance" element={<SbomCompliance />}>
              <Route index element={<ComplianceFindings />} />
              <Route path="rules" element={<ComplianceRules />} />
              <Route path="candidates" element={<ComplianceCandidates />} />
              <Route path="history" element={<ComplianceHistory />} />
            </Route>
            <Route path="policy" element={<PolicyRedirect />} />
          </Route>
          <Route path="/iso/docs" element={<IsoDocs />} />
          <Route path="*" element={<NotFound />} />
        </Route>
        <Route path="/login" element={<Navigate to="/projects" replace />} />
      </SentryRoutes>
    );
  }

  return (
    <SentryRoutes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<ProtectedRoute />}>
        {AccrualSheetRoute()}
        <Route element={<AppLayout />}>
          <Route path="/" element={<Landing />} />
          <Route element={<ProjectsHubLayout />}>
            <Route path="/projects" element={<CoreProjects />} />
            <Route path="/scorecard" element={<ScorecardProjects />} />
            <Route path="/scorecard/global" element={<GlobalDashboard />} />
            <Route element={<PermissionRoute require={Action.PORTFOLIO_VIEW} />}>
              <Route path="/portfolio" element={<PortfolioPrograms />} />
              <Route path="/portfolio/programs/:programId" element={<ProgramDetail />} />
            </Route>
          </Route>
          <Route element={<PermissionRoute require={Action.PORTFOLIO_MANAGE} />}>
            <Route path="/admin/portfolio/clients" element={<PortfolioClients />} />
            <Route path="/admin/portfolio/dashboard" element={<PortfolioDashboard />} />
          </Route>
          <Route path="/admin/portfolio" element={<Navigate to="/portfolio" replace />} />
          <Route
            path="/admin/portfolio/programs/:programId"
            element={<LegacyPortfolioProgramRedirect />}
          />
          <Route element={<PermissionRoute require={Action.PROJECTS_MANAGE} />}>
            <Route path="/projects/new" element={<ProjectFormPage />} />
          </Route>
          <Route
            element={
              <PermissionRoute requireAny={[Action.PROJECTS_EDIT, Action.PROJECTS_MANAGE]} />
            }
          >
            <Route path="/projects/:id/edit" element={<ProjectFormPage />} />
          </Route>
          <Route path="/projects/:id" element={<ProjectHubLayout />}>
            <Route index element={<Navigate to="tracker" replace />} />
            <Route path="overview" element={<Navigate to="../tracker" replace />} />
            <Route element={<PermissionRoute require={Action.SCORECARD_VIEW} />}>
              <Route path="scorecard" element={<ProjectDetail />} />
            </Route>
            <Route element={<PermissionRoute require={Action.TRACKER_VIEW} />}>
              <Route path="tracker" element={<ProjectTrackerDetail />} />
            </Route>
            <Route element={<PermissionRoute require={Action.PORTFOLIO_VIEW} />}>
              <Route path="portfolio" element={<ProjectPortfolio />} />
            </Route>
            <Route element={<PermissionRoute require={Action.SBOM_VIEW} />}>
              <Route path="sbom" element={<ProjectSbom />} />
            </Route>
            <Route element={<PermissionRoute require={Action.TRACKER_MANAGE} />}>
              <Route path="closure" element={<ProjectClosureDocument />} />
            </Route>
          </Route>
          <Route path="/scorecard/:id" element={<LegacyScorecardRedirect />} />
          <Route path="/tracker/my-report" element={<MyReport />} />
          <Route path="/tracker/my-report/:periodId" element={<MyReport />} />
          <Route path="/tracker/my-reports" element={<MyReportHistory />} />
          <Route path="/tracker/how-to-report" element={<HowToReport />} />
          <Route path="/tracker/projects/:projectId" element={<LegacyTrackerRedirect />} />
          <Route element={<PermissionRoute require={Action.TRACKER_MANAGE} />}>
            <Route path="/tracker/invoices/:invoiceId" element={<InvoiceDetail />} />
          </Route>
          <Route path="/capacity/insights" element={<CapacityInsights />} />
          <Route path="/capacity/allocation" element={<CapacityAllocation />} />
          <Route path="/capacity/planner" element={<CapacityPlanner />} />
          <Route path="/playbook" element={<Playbook />} />
          <Route path="/events" element={<Events />} />
          <Route path="/events/dashboard" element={<EventsDashboard />} />
          <Route path="/events/:id" element={<EventDetail />} />
          <Route path="/devstack" element={<DevstackCatalog />} />
          <Route path="/devstack/:id" element={<EntryDetail />} />
          <Route element={<PermissionRoute require={Action.SBOM_VIEW} />}>
            <Route path="/sbom" element={<SbomPage />}>
              <Route index element={<SbomSearch />} />
              <Route path="coverage" element={<SbomCoverage />} />
              <Route path="compliance" element={<SbomCompliance />}>
                <Route index element={<ComplianceFindings />} />
                <Route path="rules" element={<ComplianceRules />} />
                <Route path="candidates" element={<ComplianceCandidates />} />
                <Route path="history" element={<ComplianceHistory />} />
              </Route>
              <Route path="policy" element={<PolicyRedirect />} />
            </Route>
          </Route>
          <Route
            element={
              <PermissionRoute
                requireAny={[Action.ADMIN_USERS, Action.TRACKER_MANAGE_ALL_REPORTS]}
              />
            }
          >
            <Route path="/admin" element={<Admin />}>
              <Route element={<PermissionRoute require={Action.ADMIN_USERS} />}>
                {AdminCoreRoutes()}
              </Route>
              {AdminTrackerRoutes()}
            </Route>
          </Route>
          <Route path="/iso/docs" element={<IsoDocs />} />
          <Route element={<PermissionRoute require={Action.ISO_VIEW} />}>
            <Route path="/iso" element={<IsoPage />}>
              <Route path="snapshots" element={<ISOSnapshots />} />
              <Route path="snapshots/:id" element={<ISOSnapshotDetail />} />
            </Route>
          </Route>
          <Route path="*" element={<NotFound />} />
        </Route>
      </Route>
    </SentryRoutes>
  );
}

function ErrorFallback({ error }: Readonly<{ error: unknown }>): JSX.Element {
  const message = error instanceof Error ? error.message : String(error);
  return (
    <div className="min-h-screen flex items-center justify-center bg-background p-8">
      <div className="max-w-md w-full text-center space-y-4">
        <h1 className="text-2xl font-semibold text-foreground">Something went wrong</h1>
        <p className="text-muted-foreground">
          An unexpected error occurred. Please try refreshing the page.
        </p>
        {message && (
          <pre className="text-xs text-left bg-muted p-4 rounded-md overflow-auto max-h-40">
            {message}
          </pre>
        )}
        <button
          type="button"
          onClick={() => globalThis.location.reload()}
          className="inline-flex items-center justify-center rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:bg-primary/90 transition-colors"
        >
          Try again
        </button>
      </div>
    </div>
  );
}

const sentryFallback = ({ error }: { error: unknown }): JSX.Element => (
  <ErrorFallback error={error} />
);

function App(): JSX.Element {
  return (
    <Sentry.ErrorBoundary fallback={sentryFallback}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </Sentry.ErrorBoundary>
  );
}

export default App;
