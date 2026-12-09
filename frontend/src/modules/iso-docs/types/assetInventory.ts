export type DeviceStatus = 'Active' | 'Stored' | 'Retired' | 'Sold' | 'Returned';

export type TransferDestination = 'person' | 'storage' | 'retired' | 'sold' | 'returned';

export type MovementStatus =
  | 'Assigned'
  | 'Transferred'
  | 'Stored'
  | 'Retired'
  | 'Sold'
  | 'Returned';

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
  asset_owner: string | null;
}

export interface MovementResponse {
  row_id: string;
  date: string;
  from_user: string | null;
  to_user: string | null;
  status: MovementStatus;
  document: string | null;
}

export interface DeviceCreate {
  equipment_name: string;
  description?: string | null;
  model?: string | null;
  serial_number: string;
  asset_owner: string;
  holder?: string | null;
  date: string;
  document?: string | null;
}

export interface TransferRequest {
  destination: TransferDestination;
  to_user?: string | null;
  date: string;
  document?: string | null;
}

export interface DeviceUpdate {
  equipment_name?: string;
  description?: string | null;
  model?: string | null;
  asset_owner?: string;
  serial_number?: string;
}
