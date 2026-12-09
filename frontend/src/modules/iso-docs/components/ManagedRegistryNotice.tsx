import { Info } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useIsoDocTree } from '../hooks/useIsoDocTree';
import type { IsoDocTreeNode } from '../types/isoDocs';

const ASSET_INVENTORY_WIDGET_KEY = 'asset_inventory';
const WIDGET_TITLE = 'Asset Inventory - Devices';

function findWidget(nodes: readonly IsoDocTreeNode[]): IsoDocTreeNode | null {
  for (const node of nodes) {
    if (node.widget_key === ASSET_INVENTORY_WIDGET_KEY) return node;
    const found = findWidget(node.children);
    if (found) return found;
  }
  return null;
}

/**
 * Points a managed registry at the widget that writes it. The widget is located by its key in
 * the (already cached) docs tree because its slug follows its title and can change.
 */
export function ManagedRegistryNotice(): JSX.Element {
  const { data: tree = [] } = useIsoDocTree();
  const widget = findWidget(tree);
  return (
    <p className="flex items-center gap-1.5 text-sm text-muted-foreground" data-print-hide>
      <Info className="h-3.5 w-3.5 shrink-0" />
      Managed from
      {widget ? (
        <Link
          to={`/iso/docs?page=${encodeURIComponent(widget.slug)}`}
          className="text-primary hover:underline"
        >
          {widget.title}
        </Link>
      ) : (
        <span>{WIDGET_TITLE}</span>
      )}
    </p>
  );
}
