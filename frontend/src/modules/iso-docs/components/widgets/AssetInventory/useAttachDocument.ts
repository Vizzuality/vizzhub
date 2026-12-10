import { useUploadMovementDocument } from '../../../hooks/useAssetInventory';
import { errorDetail } from './utils';

export interface AttachDocument {
  /** Resolves to an error message, or null when there was nothing to upload or it worked. */
  readonly attach: (
    movementId: string | null | undefined,
    file: File | null,
  ) => Promise<string | null>;
  readonly isPending: boolean;
}

/** Uploads the document of a movement that was just saved. */
export function useAttachDocument(): AttachDocument {
  const upload = useUploadMovementDocument();
  const attach: AttachDocument['attach'] = async (movementId, file) => {
    if (!file || !movementId) return null;
    try {
      await upload.mutateAsync({ movementId, file });
      return null;
    } catch (err) {
      return errorDetail(err, 'Upload failed');
    }
  };
  return { attach, isPending: upload.isPending };
}
