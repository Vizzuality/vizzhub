import { documentLabel, formatDate, licenseLabel, licenseName, shortSha } from './sbomFormat';
import type { DocumentSummary, PlatformService, SbomComponent } from '../types/sbom';

export interface PrintableDocument {
  readonly doc: DocumentSummary;
  readonly components: SbomComponent[];
}

interface Props {
  readonly projectName: string;
  readonly projectCode: string | null;
  readonly clientName: string | null;
  readonly generatedOn: string;
  readonly documents: PrintableDocument[];
  readonly services: PlatformService[];
}

const CELL = 'border px-2 py-1 text-left align-top';
const HEAD_CELL = `${CELL} bg-muted font-medium`;

function mergeLicenses(documents: PrintableDocument[]): [string, number][] {
  const totals = new Map<string, number>();
  for (const { doc } of documents) {
    for (const entry of doc.licenses) {
      const name = licenseName(entry);
      totals.set(name, (totals.get(name) ?? 0) + Number(entry.count ?? 0));
    }
  }
  return [...totals.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}

export function SbomPrintDocument({
  projectName,
  projectCode,
  clientName,
  generatedOn,
  documents,
  services,
}: Props): JSX.Element {
  return (
    <article data-sbom-document className="hidden space-y-5 text-sm leading-relaxed">
      <h1 className="text-2xl font-semibold">Software Bill of Materials</h1>
      <table aria-label="Project" className="w-full border-collapse">
        <tbody>
          {(
            [
              ['Project', projectName],
              ['Code', projectCode ?? '-'],
              ['Client', clientName ?? '-'],
              ['Date', generatedOn],
            ] as [string, string][]
          ).map(([field, value]) => (
            <tr key={field}>
              <th scope="row" className={`${HEAD_CELL} w-40`}>
                {field}
              </th>
              <td className={CELL}>{value}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Images</h2>
        <table aria-label="Images" className="w-full border-collapse">
          <thead>
            <tr>
              <th className={HEAD_CELL}>Component</th>
              <th className={HEAD_CELL}>Image</th>
              <th className={HEAD_CELL}>Digest</th>
              <th className={HEAD_CELL}>Commit</th>
              <th className={HEAD_CELL}>Deployed</th>
              <th className={HEAD_CELL}>Components</th>
            </tr>
          </thead>
          <tbody>
            {documents.map(({ doc }) => (
              <tr key={doc.id}>
                <td className={CELL}>{documentLabel(doc)}</td>
                <td className={`${CELL} break-all`}>{doc.image}</td>
                <td className={`${CELL} font-mono break-all`}>{doc.digest}</td>
                <td className={`${CELL} font-mono`}>{shortSha(doc.commit_sha)}</td>
                <td className={`${CELL} tabular-nums`}>{formatDate(doc.received_at)}</td>
                <td className={`${CELL} tabular-nums`}>{doc.component_count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Platform and managed services</h2>
        <table aria-label="Platform and managed services" className="w-full border-collapse">
          <thead>
            <tr>
              <th className={HEAD_CELL}>Name</th>
              <th className={HEAD_CELL}>Version</th>
              <th className={HEAD_CELL}>Provider</th>
            </tr>
          </thead>
          <tbody>
            {services.map((s) => (
              <tr key={s.id}>
                <td className={CELL}>{s.name}</td>
                <td className={`${CELL} tabular-nums`}>{s.version ?? 'unknown'}</td>
                <td className={CELL}>{s.provider ?? '-'}</td>
              </tr>
            ))}
            {services.length === 0 && (
              <tr>
                <td colSpan={3} className={CELL}>
                  None declared
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">License summary</h2>
        <ul className="list-disc pl-6">
          {mergeLicenses(documents).map(([name, count]) => (
            <li key={name}>{licenseLabel({ name, count })}</li>
          ))}
        </ul>
      </section>

      {documents.map(({ doc, components }) => (
        <section key={doc.id} className="space-y-2">
          <h2 className="text-lg font-semibold">Components: {documentLabel(doc)}</h2>
          <table aria-label={`Components ${documentLabel(doc)}`} className="w-full border-collapse">
            <thead>
              <tr>
                <th className={HEAD_CELL}>Name</th>
                <th className={HEAD_CELL}>Version</th>
                <th className={HEAD_CELL}>Type</th>
                <th className={HEAD_CELL}>Licenses</th>
              </tr>
            </thead>
            <tbody>
              {components.map((c, i) => (
                <tr key={`${c.name}-${c.version}-${c.purl ?? c.type}-${i}`}>
                  <td className={CELL}>{c.name}</td>
                  <td className={`${CELL} tabular-nums`}>{c.version ?? '-'}</td>
                  <td className={CELL}>{c.type}</td>
                  <td className={CELL}>{c.licenses.join(', ') || '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      ))}
    </article>
  );
}
