const STATUS_LABELS: Record<string, string> = {
  proposal: 'Proposal',
  live: 'Live',
  finished: 'Finished',
};

export function getStatusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status;
}

/** Mirrors CLOSURE_DOCUMENTS_FROM in backend/app/core/services/project_closure.py. */
const CLOSURE_DOCUMENTS_FROM = '2026-05-07';

interface ClosableProject {
  status: string;
  finished_at: string | null;
  end_date: string | null;
}

export function hasClosureDocument(project: ClosableProject): boolean {
  const closureDate = project.finished_at ?? project.end_date;
  return project.status === 'finished' && !!closureDate && closureDate >= CLOSURE_DOCUMENTS_FROM;
}
