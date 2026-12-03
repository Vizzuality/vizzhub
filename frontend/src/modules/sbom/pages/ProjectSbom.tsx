import { useCallback, useEffect, useState } from 'react';
import { Download } from 'lucide-react';
import { Button } from '@/shared/components/ui/button';
import { LoadingSpinner } from '@/shared/components/ui/loading-spinner';
import { useUrlState } from '@/shared/hooks/useUrlState';
import { useProjectContext } from '@/core/contexts/ProjectContext';
import { Action, usePermission } from '@/core/permissions';
import { useDownload } from '@/core/hooks/useDownload';
import { SbomSummaryCard } from '../components/SbomSummaryCard';
import { SbomComponentsTable } from '../components/SbomComponentsTable';
import { componentsUrlSchema } from '../components/componentsUrlSchema';
import { PlatformServicesSection } from '../components/PlatformServicesSection';
import { SbomPrintDocument } from '../components/SbomPrintDocument';
import type { PrintableDocument } from '../components/SbomPrintDocument';
import { documentLabel, formatDate, shortSha } from '../components/sbomFormat';
import { useProjectSbom, useSbomHistory } from '../hooks/useSbom';
import { sbomApi } from '../services/sbom';
import type { DocumentSummary, PlatformService, SbomComponent, SbomFormat } from '../types/sbom';

const PRINT_STYLE_ID = 'sbom-print-style';
const PRINT_PAGE_SIZE = 200;

// Same isolation as the closure document: hide everything outside the printed article.
const PRINT_CSS = `
  @media print {
    body *:not(:has([data-sbom-document])):not([data-sbom-document]):not([data-sbom-document] *) {
      display: none !important;
    }
    html, body, [data-sbom-document], body :has([data-sbom-document]) {
      display: block !important; position: static !important;
      overflow: visible !important; height: auto !important;
      max-height: none !important; min-height: 0 !important;
      width: 100% !important; flex: none !important;
      margin: 0 !important; transform: none !important;
      box-shadow: none !important; border: none !important;
    }
    [data-sbom-document] { color: #000 !important; background: #fff !important; }
    [data-sbom-document] table { border-collapse: collapse !important; font-size: 10px; }
    [data-sbom-document] th, [data-sbom-document] td { border: 1px solid #999 !important; }
    @page { margin: 1.5cm; }
  }
`;

async function fetchAllComponents(documentId: string): Promise<SbomComponent[]> {
  const all: SbomComponent[] = [];
  let page = 1;
  for (;;) {
    const result = await sbomApi.listComponents(documentId, {
      page,
      page_size: PRINT_PAGE_SIZE,
    });
    all.push(...result.items);
    if (result.items.length === 0 || all.length >= result.total) return all;
    page += 1;
  }
}

function printCurrentPage(): void {
  const style = document.createElement('style');
  style.id = PRINT_STYLE_ID;
  style.textContent = PRINT_CSS;
  document.head.appendChild(style);
  globalThis.print();
  style.remove();
}

function ExportControls({
  projectId,
  projectCode,
  selected,
  onPdf,
  pdfBusy,
  hasProduction,
}: Readonly<{
  projectId: string;
  projectCode: string | null;
  selected: DocumentSummary;
  onPdf: () => void;
  pdfBusy: boolean;
  hasProduction: boolean;
}>): JSX.Element {
  const { run, isDownloading, error } = useDownload();
  const base = projectCode ?? projectId;
  const downloadSelected = (format: SbomFormat): void => {
    void run(
      () => sbomApi.downloadDocument(selected.id, format),
      `${base}-${selected.component}-${format}.json`,
    );
  };
  const downloadAll = (): void => {
    void run(() => sbomApi.downloadProject(projectId, 'cyclonedx'), `${base}-sbom.zip`);
  };
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button
        type="button"
        size="sm"
        variant="outline"
        disabled={isDownloading}
        onClick={() => downloadSelected('cyclonedx')}
      >
        <Download className="w-4 h-4" /> CycloneDX
      </Button>
      <Button
        type="button"
        size="sm"
        variant="outline"
        disabled={isDownloading}
        onClick={() => downloadSelected('spdx')}
      >
        <Download className="w-4 h-4" /> SPDX
      </Button>
      <Button
        type="button"
        size="sm"
        variant="outline"
        disabled={isDownloading || !hasProduction}
        onClick={downloadAll}
      >
        <Download className="w-4 h-4" /> All images (.zip)
      </Button>
      <Button type="button" size="sm" disabled={pdfBusy || !hasProduction} onClick={onPdf}>
        <Download className="w-4 h-4" /> Download PDF
      </Button>
      {error && (
        <span role="alert" className="text-sm text-destructive">
          {error}
        </span>
      )}
    </div>
  );
}

function StagingDocuments({ docs }: Readonly<{ docs: DocumentSummary[] }>): JSX.Element | null {
  const [open, setOpen] = useState(false);
  if (docs.length === 0) return null;
  return (
    <details
      open={open}
      onToggle={(e) => setOpen(e.currentTarget.open)}
      className="rounded-lg border bg-card"
    >
      <summary className="cursor-pointer px-4 py-2 text-sm font-medium">
        Staging ({docs.length})
      </summary>
      <div className="grid gap-4 p-4 lg:grid-cols-2">
        {docs.map((d) => (
          <SbomSummaryCard key={d.id} doc={d} />
        ))}
      </div>
    </details>
  );
}

function HistoryList({ projectId }: Readonly<{ projectId: string }>): JSX.Element {
  const { data, isError } = useSbomHistory(projectId);
  const [open, setOpen] = useState(false);
  return (
    <details
      open={open}
      onToggle={(e) => setOpen(e.currentTarget.open)}
      className="rounded-lg border bg-card"
    >
      <summary className="cursor-pointer px-4 py-2 text-sm font-medium">
        History{data ? ` (${data.length})` : ''}
      </summary>
      {isError && (
        <p role="alert" className="px-4 py-2 text-sm text-destructive">
          Could not load history
        </p>
      )}
      <ul className="divide-y text-sm">
        {data?.map((d) => (
          <li key={d.id} className="flex flex-wrap gap-x-4 px-4 py-2">
            <span>{documentLabel(d)}</span>
            <span className="font-mono tabular-nums">{shortSha(d.commit_sha)}</span>
            <span className="font-mono tabular-nums">{formatDate(d.received_at)}</span>
            <span className="text-muted-foreground">{d.is_current ? 'current' : 'superseded'}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}

export default function ProjectSbom(): JSX.Element {
  const { project, projectId } = useProjectContext();
  const canExport = usePermission(Action.SBOM_EXPORT);
  const { data: docs, isLoading, isError } = useProjectSbom(projectId);
  const { state, setState } = useUrlState(componentsUrlSchema);
  const [printable, setPrintable] = useState<{
    documents: PrintableDocument[];
    services: PlatformService[];
  } | null>(null);
  const [preparing, setPreparing] = useState(false);
  const [printError, setPrintError] = useState(false);

  useEffect(() => {
    if (printable === null) return;
    printCurrentPage();
  }, [printable]);

  const preparePdf = useCallback(
    async (list: DocumentSummary[]): Promise<void> => {
      setPreparing(true);
      setPrintError(false);
      try {
        const [documents, services] = await Promise.all([
          Promise.all(
            list.map(async (doc) => ({
              doc,
              components: await fetchAllComponents(doc.id),
            })),
          ),
          sbomApi.listPlatform(projectId),
        ]);
        setPrintable({ documents, services });
      } catch {
        setPrintError(true);
      } finally {
        setPreparing(false);
      }
    },
    [projectId],
  );

  if (isLoading) return <LoadingSpinner />;
  if (isError) {
    return (
      <p role="alert" className="text-sm text-destructive py-8 text-center">
        Could not load SBOM
      </p>
    );
  }
  if (!docs || docs.length === 0) {
    return (
      <div className="space-y-6">
        <p className="text-muted-foreground text-sm py-8 text-center">
          No SBOM yet. SBOMs arrive with production deploys.
        </p>
        <PlatformServicesSection projectId={projectId} />
      </div>
    );
  }

  const productionDocs = docs.filter((d) => d.environment_kind === 'production');
  const stagingDocs = docs.filter((d) => d.environment_kind === 'staging');
  const selected = docs.find((d) => d.id === state.doc) ?? docs[0];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        {project.status === 'finished' ? (
          <p className="text-sm font-medium">Delivery SBOM</p>
        ) : (
          <p className="text-sm text-muted-foreground">Current production SBOMs</p>
        )}
        {canExport && (
          <ExportControls
            projectId={projectId}
            projectCode={project.code}
            selected={selected}
            pdfBusy={preparing}
            hasProduction={productionDocs.length > 0}
            onPdf={() => void preparePdf(productionDocs)}
          />
        )}
      </div>
      {printError && (
        <p role="alert" className="text-sm text-destructive">
          Could not prepare the PDF
        </p>
      )}

      <h2 className="text-base font-semibold">Production</h2>
      {productionDocs.length === 0 ? (
        <p className="text-sm text-muted-foreground">No production SBOM yet.</p>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {productionDocs.map((d) => (
            <SbomSummaryCard key={d.id} doc={d} />
          ))}
        </div>
      )}
      <StagingDocuments docs={stagingDocs} />

      <div className="space-y-3">
        <div className="flex items-center gap-3">
          <h2 className="text-base font-semibold">Components</h2>
          {docs.length > 1 && (
            <select
              aria-label="Image"
              className="h-8 rounded-md border bg-card px-2 text-sm"
              value={selected.id}
              onChange={(e) => setState({ doc: e.target.value, page: 1 })}
            >
              {docs.map((d) => (
                <option key={d.id} value={d.id}>
                  {documentLabel(d)}
                </option>
              ))}
            </select>
          )}
        </div>
        <SbomComponentsTable documentId={selected.id} />
      </div>

      <PlatformServicesSection projectId={projectId} />

      <HistoryList projectId={projectId} />

      {canExport && printable && (
        <SbomPrintDocument
          projectName={project.name}
          projectCode={project.code}
          clientName={project.client_name}
          generatedOn={new Date().toISOString().slice(0, 10)}
          documents={printable.documents}
          services={printable.services}
        />
      )}
    </div>
  );
}
