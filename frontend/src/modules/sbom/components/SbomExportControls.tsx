import { Download } from 'lucide-react';
import { Button } from '@/shared/components/ui/button';
import { useDownload } from '@/core/hooks/useDownload';
import { sbomApi } from '../services/sbom';
import type { DocumentSummary, SbomFormat } from '../types/sbom';

export function SbomExportControls({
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
