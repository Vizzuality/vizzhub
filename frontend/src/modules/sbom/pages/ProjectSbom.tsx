import { useCallback, useEffect, useState } from 'react';
import { LoadingSpinner } from '@/shared/components/ui/loading-spinner';
import { useUrlState } from '@/shared/hooks/useUrlState';
import { useProjectContext } from '@/core/contexts/ProjectContext';
import { Action, usePermission } from '@/core/permissions';
import { SbomSummaryCard } from '../components/SbomSummaryCard';
import { SbomComponentsTable } from '../components/SbomComponentsTable';
import { componentsUrlSchema } from '../components/componentsUrlSchema';
import { DeployEnvironmentsSection } from '../components/DeployEnvironmentsSection';
import { CollectorComponentsSection } from '../components/CollectorComponentsSection';
import { ProjectPolicySection } from '../components/ProjectPolicySection';
import { PlatformServicesSection } from '../components/PlatformServicesSection';
import { SbomPrintDocument } from '../components/SbomPrintDocument';
import type { PrintableDocument } from '../components/SbomPrintDocument';
import { SbomExportControls } from '../components/SbomExportControls';
import { HistoryList, StagingDocuments } from '../components/SbomDisclosures';
import { fetchAllComponents, printCurrentPage } from '../components/sbomPrint';
import { documentLabel } from '../components/sbomFormat';
import { useProjectSbom } from '../hooks/useSbom';
import { sbomApi } from '../services/sbom';
import type { DocumentSummary, PlatformService } from '../types/sbom';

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
        <ProjectPolicySection projectId={projectId} />
        <PlatformServicesSection projectId={projectId} />
        <DeployEnvironmentsSection projectId={projectId} />
        <CollectorComponentsSection projectId={projectId} />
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
          <SbomExportControls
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

      <ProjectPolicySection projectId={projectId} />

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

      <DeployEnvironmentsSection projectId={projectId} />
      <CollectorComponentsSection projectId={projectId} />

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
