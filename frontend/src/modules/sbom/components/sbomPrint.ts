import { sbomApi } from '../services/sbom';
import type { SbomComponent } from '../types/sbom';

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

export async function fetchAllComponents(documentId: string): Promise<SbomComponent[]> {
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

export function printCurrentPage(): void {
  const style = document.createElement('style');
  style.id = PRINT_STYLE_ID;
  style.textContent = PRINT_CSS;
  document.head.appendChild(style);
  globalThis.print();
  style.remove();
}
