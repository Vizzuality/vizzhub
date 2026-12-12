/**
 * Centralized query keys for React Query.
 *
 * Using typed constants prevents typos and makes refactoring easier.
 * All hooks should import keys from here instead of using string literals.
 */

import type { ProjectListParams } from '@/types';

export const queryKeys = {
  projects: {
    all: ['projects'] as const,
    list: (params: ProjectListParams) => ['projects', 'list', params] as const,
    scorecardList: (params: ProjectListParams) => ['projects', 'scorecard-list', params] as const,
    summary: ['projects', 'summary'] as const,
    allSummary: ['projects', 'all-summary'] as const,
    activeSummary: ['projects', 'active-summary'] as const,
    projectManagers: ['projects', 'project-managers'] as const,
    copperOpportunities: ['projects', 'copper-opportunities'] as const,
    scorecardSummary: ['projects', 'scorecard-summary'] as const,
    detail: (id: string) => ['projects', id] as const,
    githubToken: (id: string) => ['projects', id, 'github-token'] as const,
    closureDocument: (id: string) => ['projects', id, 'closure-document'] as const,
    budgetPreview: (amount: number, currency: string, startDate: string) =>
      ['projects', 'budget-preview', amount, currency, startDate] as const,
  },
  metrics: {
    byProject: (projectId: string) => ['metrics', projectId] as const,
    byPeriod: (projectId: string, year: number, month: number) =>
      ['metrics', projectId, year, month] as const,
  },
  scores: {
    all: ['scores'] as const,
    byProject: (projectId: string) => ['scores', projectId] as const,
    byPeriod: (projectId: string, year: number, month: number) =>
      ['scores', projectId, year, month] as const,
    history: (projectId: string, limit: number) =>
      ['scores', projectId, 'history', limit] as const,
    batch: (ids: string[]) => ['scores', 'batch', ...[...ids].sort((a, b) => a.localeCompare(b))] as const,
  },
  config: {
    all: ['config'] as const,
    parameters: ['config', 'parameters'] as const,
    validation: ['config', 'validation'] as const,
  },
  snapshots: {
    byProject: (projectId: string) => ['snapshots', projectId] as const,
    history: (projectId: string, limit: number) =>
      ['snapshots', projectId, 'history', limit] as const,
    detail: (projectId: string, year: number, month: number) =>
      ['snapshots', projectId, year, month] as const,
  },
  jobs: {
    all: ['jobs'] as const,
    byProject: (projectId: string) => ['jobs', 'project', projectId] as const,
    detail: (jobId: string) => ['jobs', 'detail', jobId] as const,
  },
  global: {
    all: ['global'] as const,
    record: (year: number, month: number) => ['global', 'record', year, month] as const,
    history: (limit?: number) => ['global', 'history', limit] as const,
    availableMonths: ['global', 'available-months'] as const,
  },
  notifications: {
    all: ['notifications'] as const,
    list: (filters: {
      project_id?: string;
      alert_definition_id?: number;
      start_date?: string;
      end_date?: string;
      page?: number;
      page_size?: number;
    }) => ['notifications', 'list', filters] as const,
    stats: ['notifications', 'stats'] as const,
  },
  silences: {
    all: ['silences'] as const,
    list: (projectId?: string) => ['silences', 'list', projectId] as const,
  },
  alertDefinitions: {
    all: ['alertDefinitions'] as const,
    templates: (alertId: number) => ['alertDefinitions', alertId, 'templates'] as const,
  },
  scheduledJobs: {
    all: ['scheduledJobs'] as const,
  },
  commands: {
    all: ['commands'] as const,
    list: (params: { status?: string; module?: string }) =>
      ['commands', 'list', params] as const,
  },
  users: {
    all: ['users'] as const,
    summaries: ['users', 'summaries'] as const,
    detail: (id: string) => ['users', id] as const,
    roles: ['users', 'roles'] as const,
  },
  assets: {
    all: ['assets'] as const,
    list: (params: { page?: number; content_type?: string }) =>
      ['assets', 'list', params] as const,
    images: (source: string) => ['assets', 'images', source] as const,
  },
  iso: {
    config: {
      all: ['iso', 'config'] as const,
      googleWorkspace: ['iso', 'config', 'googleWorkspace'] as const,
      github: ['iso', 'config', 'github'] as const,
      jira: ['iso', 'config', 'jira'] as const,
      drive: ['iso', 'config', 'drive'] as const,
    },
    snapshots: {
      all: ['iso', 'snapshots'] as const,
      list: (params: { provider?: string; page?: number; page_size?: number }) =>
        ['iso', 'snapshots', 'list', params] as const,
      detail: (id: string) => ['iso', 'snapshots', id] as const,
    },
    reviews: {
      all: ['iso', 'reviews'] as const,
      list: (params: { status?: string; page?: number; page_size?: number }) =>
        ['iso', 'reviews', 'list', params] as const,
      detail: (id: string) => ['iso', 'reviews', id] as const,
      bySnapshot: (snapshotId: string) =>
        ['iso', 'reviews', 'bySnapshot', snapshotId] as const,
    },
  },
  programs: {
    all: ['programs'] as const,
    list: ['programs', 'list'] as const,
  },
  currencies: {
    all: ['currencies'] as const,
  },
  functionalAreas: {
    all: ['functionalAreas'] as const,
  },
  rates: {
    all: ['rates'] as const,
  },
  integrations: {
    status: ['integrations', 'status'] as const,
    slackChannels: ['integrations', 'slack', 'channels'] as const,
  },
  capacity: {
    insights: (startDate: string, endDate: string) =>
      ['capacity', 'insights', startDate, endDate] as const,
    faDetail: (fa: string, startDate: string, endDate: string) =>
      ['capacity', 'fa-detail', fa, startDate, endDate] as const,
    userDetail: (userId: string, startDate: string, endDate: string) =>
      ['capacity', 'user-detail', userId, startDate, endDate] as const,
    reportableUsers: ['capacity', 'reportable-users'] as const,
    plannableProjects: ['capacity', 'plannable-projects'] as const,
    allocationUsers: (startDate?: string, endDate?: string) =>
      ['capacity', 'allocation-users', startDate, endDate] as const,
    allocationProjects: (startDate?: string, endDate?: string) =>
      ['capacity', 'allocation-projects', startDate, endDate] as const,
    planner: (start: string, end: string, groupBy: string) =>
      ['capacity', 'planner', start, end, groupBy] as const,
    plannerUpdatedAt: (start: string, end: string) =>
      ['capacity', 'planner', 'updated-at', start, end] as const,
    plannerSuggestions: (month: string) =>
      ['capacity', 'planner', 'suggestions', month] as const,
  },
  accrual: {
    periods: {
      all: ['accrual', 'periods'] as const,
      list: () => ['accrual', 'periods', 'list'] as const,
      current: () => ['accrual', 'periods', 'current'] as const,
      detail: (id: string) => ['accrual', 'periods', id] as const,
    },
    cells: {
      all: ['accrual', 'cells'] as const,
      grid: (filters: Record<string, unknown>) =>
        ['accrual', 'cells', 'grid', filters] as const,
    },
    lines: {
      all: ['accrual', 'lines'] as const,
      detail: (id: string) => ['accrual', 'lines', id] as const,
    },
    dashboard: {
      all: ['accrual', 'dashboard'] as const,
      monthly: (filters: Record<string, unknown>) =>
        ['accrual', 'dashboard', 'monthly', filters] as const,
      byProject: (filters: Record<string, unknown>) =>
        ['accrual', 'dashboard', 'by-project', filters] as const,
    },
  },
  tracker: {
    periods: {
      all: ['tracker', 'periods'] as const,
      list: () => ['tracker', 'periods', 'list'] as const,
      detail: (id: string) => ['tracker', 'periods', id] as const,
    },
    reports: {
      all: ['tracker', 'reports'] as const,
      byPeriod: (periodId: string) =>
        ['tracker', 'reports', 'period', periodId] as const,
      detail: (id: string) => ['tracker', 'reports', id] as const,
    },
    costs: {
      batch: (ids: string[]) =>
        ['tracker', 'costs', 'batch', ...[...ids].sort((a, b) => a.localeCompare(b))] as const,
    },
    budgetLines: {
      byProject: (projectId: string) =>
        ['tracker', 'budget-lines', projectId] as const,
    },
    progress: {
      byProject: (projectId: string) =>
        ['tracker', 'progress', projectId] as const,
      batch: (ids: string[]) =>
        ['tracker', 'progress', 'batch', ...[...ids].sort((a, b) => a.localeCompare(b))] as const,
    },
    invoices: {
      byProject: (projectId: string) =>
        ['tracker', 'invoices', projectId] as const,
      all: (params: Record<string, unknown>) =>
        ['tracker', 'invoices', 'all', params] as const,
      detail: (invoiceId: string) =>
        ['tracker', 'invoices', 'detail', invoiceId] as const,
      totals: ['tracker', 'invoices', 'totals'] as const,
      postponements: (projectId: string, invoiceId: string) =>
        ['tracker', 'invoices', projectId, invoiceId, 'postponements'] as const,
    },
    nonStaffCosts: {
      byProject: (projectId: string) =>
        ['tracker', 'non-staff-costs', projectId] as const,
    },
    moods: (month: number, year: number) =>
      ['tracker', 'moods', month, year] as const,
    moodsTrend: ['tracker', 'moods', 'trend'] as const,
    settings: {
      byProject: (projectId: string) =>
        ['tracker', 'settings', projectId] as const,
    },
    jiraIssues: (periodDate: string) =>
      ['tracker', 'jira-issues', periodDate] as const,
    projectCosts: {
      summary: (projectId: string) =>
        ['tracker', 'project-costs', projectId, 'summary'] as const,
      parts: (projectId: string, periodId?: string) =>
        ['tracker', 'project-costs', projectId, 'parts', periodId] as const,
      aggregations: (projectId: string, groupBy: string) =>
        ['tracker', 'project-costs', projectId, 'aggregations', groupBy] as const,
    },
  },
  playbook: {
    tree: ['playbook', 'tree'] as const,
    page: (id: string) => ['playbook', 'page', id] as const,
    versions: (id: string) => ['playbook', 'versions', id] as const,
    version: (id: string, v: number) => ['playbook', 'version', id, v] as const,
    assetStatus: ['playbook', 'asset-status'] as const,
    publishStatus: ['playbook', 'publish', 'status'] as const,
    publishHistory: ['playbook', 'publish', 'history'] as const,
  },
  events: {
    all: ['events'] as const,
    list: (params: Record<string, unknown>) => ['events', 'list', params] as const,
    detail: (id: string) => ['events', id] as const,
    stats: (params: Record<string, unknown>) => ['events', 'stats', params] as const,
    options: ['events', 'options'] as const,
  },
  portfolio: {
    all: ['portfolio'] as const,
    clients: {
      all: ['portfolio', 'clients'] as const,
      list: (params: Record<string, unknown>) =>
        ['portfolio', 'clients', 'list', params] as const,
      options: () => [...queryKeys.portfolio.clients.all, 'options'] as const,
      copperCompanies: () => [...queryKeys.portfolio.clients.all, 'copper-companies'] as const,
      unused: () => [...queryKeys.portfolio.clients.all, 'unused'] as const,
    },
    taxonomies: ['portfolio', 'taxonomies'] as const,
    dashboard: {
      all: ['portfolio', 'dashboard'] as const,
      projects: (filters: Record<string, unknown>) =>
        ['portfolio', 'dashboard', 'projects', filters] as const,
      clients: (filters: Record<string, unknown>) =>
        ['portfolio', 'dashboard', 'clients', filters] as const,
    },
    programs: {
      all: ['portfolio', 'programs'] as const,
      index: (filters: Record<string, unknown>) =>
        ['portfolio', 'programs', 'index', filters] as const,
      detail: (id: string) => ['portfolio', 'programs', 'detail', id] as const,
      options: () => ['portfolio', 'programs', 'options'] as const,
      unassigned: () => ['portfolio', 'programs', 'unassigned'] as const,
      stages: () => ['portfolio', 'programs', 'stages'] as const,
    },
  },
  sbom: {
    all: ['sbom'] as const,
    search: (q: string, includeHistory: boolean, includeStaging: boolean) =>
      ['sbom', 'search', q, includeHistory, includeStaging] as const,
    project: (projectId: string) => ['sbom', 'project', projectId] as const,
    history: (projectId: string) => ['sbom', 'history', projectId] as const,
    components: (documentId: string, filters: Record<string, unknown>) =>
      ['sbom', 'components', documentId, filters] as const,
    coverage: () => ['sbom', 'coverage'] as const,
    platform: (projectId: string) => ['sbom', 'platform', projectId] as const,
    environments: (projectId: string) => ['sbom', 'environments', projectId] as const,
    collectorComponents: (projectId: string) =>
      ['sbom', 'collector-components', projectId] as const,
    policyFindings: (filters: Record<string, unknown>) =>
      ['sbom', 'policy', 'findings', filters] as const,
    policyStatus: () => ['sbom', 'policy', 'status'] as const,
    projectPolicy: (projectId: string) => ['sbom', 'policy', 'project', projectId] as const,
    policyExceptions: (active: boolean | undefined) =>
      ['sbom', 'policy', 'exceptions', active] as const,
    policyCatalog: () => ['sbom', 'policy', 'catalog'] as const,
    policyCandidates: (status: string) => ['sbom', 'policy', 'candidates', status] as const,
    policyCatalogHistory: (params: Record<string, string | number>) =>
      ['sbom', 'policy', 'catalog-history', params] as const,
    policyAll: () => ['sbom', 'policy'] as const,
  },
  devstack: {
    all: ['devstack'] as const,
    list: (params: Record<string, unknown>) => ['devstack', 'list', params] as const,
    detail: (id: string) => ['devstack', id] as const,
    content: (id: string) => ['devstack', 'content', id] as const,
  },
  isoDocs: {
    tree: ['iso-docs', 'tree'] as const,
    page: (id: string) => ['iso-docs', 'page', id] as const,
    versions: (id: string) => ['iso-docs', 'versions', id] as const,
    version: (id: string, v: number) => ['iso-docs', 'version', id, v] as const,
    metadata: (id: string) => ['iso-docs', 'metadata', id] as const,
    metadataSearch: (params: Record<string, string | undefined>) =>
      ['iso-docs', 'metadata', 'search', params] as const,
    textSearch: (q: string) => ['iso-docs', 'text-search', q] as const,
    driveStatus: ['iso-docs', 'drive-status'] as const,
    registryTypes: ['iso-docs', 'registry-types'] as const,
    registryType: (id: string) => ['iso-docs', 'registry-types', id] as const,
    registryRowsAll: ['iso-docs', 'registry-rows'] as const,
    registryRows: (nodeId: string, year?: number) =>
      ['iso-docs', 'registry-rows', nodeId, year] as const,
    registryYears: (nodeId: string) =>
      ['iso-docs', 'registry-years', nodeId] as const,
    notesByNode: (nodeId: string) =>
      ['iso-docs', 'notes', 'node', nodeId] as const,
    allNotes: (includeDone: boolean) =>
      ['iso-docs', 'notes', 'admin', includeDone] as const,
    assetDevices: ['iso-docs', 'asset-devices'] as const,
    assetPeople: ['iso-docs', 'asset-people'] as const,
    assetDeviceHistory: (rowId: string) =>
      ['iso-docs', 'asset-devices', rowId, 'history'] as const,
  },
} as const;
