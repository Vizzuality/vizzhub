export type DeviceStatus = 'Active' | 'Stored' | 'Retired' | 'Sold' | 'Returned';

export type TransferDestination = 'person' | 'storage' | 'retired' | 'sold' | 'returned';

export type MovementStatus =
  | 'Assigned'
  | 'Transferred'
  | 'Stored'
  | 'Retired'
  | 'Sold'
  | 'Returned';

export interface DocumentFile {
  id: string;
  filename: string;
  url: string;
}

export interface DeviceResponse {
  row_id: string;
  equipment_name: string;
  description: string | null;
  model: string | null;
  serial_number: string;
  holder: string | null;
  status: DeviceStatus;
  entry_date: string | null;
  return_date: string | null;
  delivery_doc: string | null;
  return_doc: string | null;
  delivery_file: DocumentFile | null;
  return_file: DocumentFile | null;
  asset_owner: string | null;
  /** Set only by create/transfer: the movement just written. */
  movement_id?: string | null;
}

export interface MovementResponse {
  row_id: string;
  date: string;
  from_user: string | null;
  to_user: string | null;
  status: MovementStatus;
  /** Legacy typed link, kept for movements recorded before uploads. */
  document: string | null;
  file: DocumentFile | null;
}

export interface DeviceCreate {
  equipment_name: string;
  description?: string | null;
  model?: string | null;
  serial_number: string;
  asset_owner: string;
  holder?: string | null;
  date: string;
}

export interface TransferRequest {
  destination: TransferDestination;
  to_user?: string | null;
  date: string;
}

export interface DeviceUpdate {
  equipment_name?: string;
  description?: string | null;
  model?: string | null;
  asset_owner?: string;
  serial_number?: string;
}
