import { useCallback } from 'react';
import { useParams } from 'react-router-dom';
import { Download } from 'lucide-react';
import { Button } from '@/shared/components/ui/button';
import { Card, CardContent } from '@/shared/components/ui/card';
import { LoadingSpinner } from '@/shared/components/ui/loading-spinner';
import { formatCurrency } from '@/shared/utils/evmCalculations';
import { useClosureDocument } from '@/core/hooks/useProjects';
import { getApiErrorDetail } from '@/utils/apiErrors';
import type { ClosureDocument, ClosureInvoice } from '@/core/types/project';

const PRINT_STYLE_ID = 'closure-print-style';

// Same isolation as the ISO docs print: hide everything outside the document.
const PRINT_CSS = `
  @media print {
    body *:not(:has([data-closure-document])):not([data-closure-document]):not([data-closure-document] *) {
      display: none !important;
    }
    html, body, [data-closure-document], body :has([data-closure-document]) {
      display: block !important; position: static !important;
      overflow: visible !important; height: auto !important;
      max-height: none !important; min-height: 0 !important;
      width: 100% !important; flex: none !important;
      margin: 0 !important; transform: none !important;
      box-shadow: none !important; border: none !important;
    }
    [data-closure-document] { color: #000 !important; background: #fff !important; }
    [data-closure-document] table { border-collapse: collapse !important; }
    [data-closure-document] th, [data-closure-document] td { border: 1px solid #999 !important; }
    @page { margin: 1.5cm; }
  }
`;

const DECLARATION = [
  'The contracted deliverables listed in section 1 have been delivered to the client.',
  'The validation evidence referenced for each deliverable demonstrates client acceptance.',
  'The final invoice has been issued and paid, constituting tacit acceptance of the services ' +
    'delivered, in accordance with applicable commercial practice.',
  'No outstanding claims, complaints, or disputes from the client are pending in relation to ' +
    'this project.',
];

const CELL = 'border px-3 py-1.5 text-left align-top';
const HEAD_CELL = `${CELL} bg-muted font-medium`;

function validationReference(invoice: ClosureInvoice): string {
  return invoice.code ? `Invoice ${invoice.code}` : `Milestone ${invoice.milestone}`;
}

function DocumentBody({ doc }: { readonly doc: ClosureDocument }): JSX.Element {
  const period = `${doc.start_date ?? '—'} — ${doc.end_date ?? '—'}`;
  const headerRows: [string, string][] = [
    ['Project Name', doc.project_name],
    ['Project Code', doc.project_code ?? '—'],
    ['Client', doc.client_name ?? '—'],
    ['Project Manager', doc.project_manager_name ?? '—'],
    ['Project Period', period],
    ['Closure Date', doc.closure_date],
  ];

  return (
    <article className="space-y-6 text-sm leading-relaxed">
      <h1 className="text-2xl font-semibold">Project Closure Document</h1>

      <table aria-label="Project" className="w-full border-collapse">
        <tbody>
          {headerRows.map(([field, value]) => (
            <tr key={field}>
              <th scope="row" className={`${HEAD_CELL} w-48`}>
                {field}
              </th>
              <td className={CELL}>{value}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">1. Contracted Deliverables</h2>
        <table aria-label="Deliverables" className="w-full border-collapse">
          <thead>
            <tr>
              <th className={`${HEAD_CELL} w-10`}>#</th>
              <th className={HEAD_CELL}>Deliverable</th>
              <th className={HEAD_CELL}>Status</th>
              <th className={HEAD_CELL}>Validation Reference</th>
            </tr>
          </thead>
          <tbody>
            {doc.invoices.map((invoice, i) => (
              <tr key={`${invoice.milestone}-${invoice.date}-${i}`}>
                <td className={CELL}>{i + 1}</td>
                <td className={CELL}>{invoice.milestone}</td>
                <td className={CELL}>Delivered / Validated</td>
                <td className={CELL}>{validationReference(invoice)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">2. Invoicing Status</h2>
        <table aria-label="Invoicing" className="w-full border-collapse">
          <thead>
            <tr>
              <th className={HEAD_CELL}>Invoice #</th>
              <th className={HEAD_CELL}>Date</th>
              <th className={`${HEAD_CELL} text-right`}>Amount</th>
              <th className={HEAD_CELL}>Status</th>
            </tr>
          </thead>
          <tbody>
            {doc.invoices.map((invoice, i) => (
              <tr key={`${invoice.milestone}-${invoice.date}-${i}`}>
                <td className={CELL}>{invoice.code ?? invoice.milestone}</td>
                <td className={`${CELL} tabular-nums`}>{invoice.date}</td>
                <td className={`${CELL} text-right tabular-nums`}>
                  {formatCurrency(invoice.amount, doc.currency, 2)}
                </td>
                <td className={CELL}>Paid</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p>
          <strong>Final invoice paid:</strong> Yes
        </p>
        <p>
          <strong>Date of final invoice payment:</strong> {doc.final_invoice_date ?? doc.closure_date}
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">3. Conformity Declaration</h2>
        <p>The undersigned, on behalf of Vizzuality, declares that:</p>
        <ul className="list-disc pl-6 space-y-1">
          {DECLARATION.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
        <p>
          The project is hereby formally closed. This document constitutes the evidence of
          conformity with the services delivered, in accordance with ISO 9001:2015 §8.6 (release
          of products and services).
        </p>
      </section>

      <section className="space-y-2">
        <h2 className="text-lg font-semibold">4. Authorization</h2>
        <p>
          <strong>Authorized by:</strong>
        </p>
        <p>Name: {doc.signed_by}</p>
        <p>Role: {doc.signer_role}</p>
        <p>
          Signature:{' '}
          <em>
            Reviewed and digitally signed on {doc.closure_date} by {doc.signed_by}
          </em>
        </p>
        <p>Date: {doc.closure_date}</p>
      </section>
    </article>
  );
}

export default function ProjectClosureDocument(): JSX.Element {
  const { id } = useParams<{ id: string }>();
  const { data: doc, isLoading, error } = useClosureDocument(id ?? '');

  const handleDownload = useCallback((): void => {
    const style = document.createElement('style');
    style.id = PRINT_STYLE_ID;
    style.textContent = PRINT_CSS;
    document.head.appendChild(style);
    globalThis.print();
    style.remove();
  }, []);

  if (isLoading) return <LoadingSpinner />;
  if (error || !doc) {
    return (
      <p className="text-muted-foreground text-sm py-8 text-center">
        {getApiErrorDetail(error, 'This project has no closure document.')}
      </p>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex justify-end">
        <Button type="button" size="sm" onClick={handleDownload}>
          <Download className="w-4 h-4 mr-2" /> Download PDF
        </Button>
      </div>
      <Card>
        <CardContent className="p-8 max-w-4xl mx-auto" data-closure-document>
          <DocumentBody doc={doc} />
        </CardContent>
      </Card>
    </div>
  );
}
