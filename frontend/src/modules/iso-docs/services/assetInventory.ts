import api from '@/core/services/client';
import type {
  DeviceCreate,
  DeviceResponse,
  DeviceUpdate,
  MovementResponse,
  TransferRequest,
} from '../types/assetInventory';

const ROOT = '/iso-docs/asset-inventory';
const BASE = `${ROOT}/devices`;

export const assetInventoryApi = {
  listPeople: async (): Promise<string[]> => {
    const { data } = await api.get<string[]>(`${ROOT}/people`);
    return data;
  },

  listDevices: async (): Promise<DeviceResponse[]> => {
    const { data } = await api.get<DeviceResponse[]>(BASE);
    return data;
  },

  getHistory: async (rowId: string): Promise<MovementResponse[]> => {
    const { data } = await api.get<MovementResponse[]>(`${BASE}/${rowId}/history`);
    return data;
  },

  createDevice: async (body: DeviceCreate): Promise<DeviceResponse> => {
    const { data } = await api.post<DeviceResponse>(BASE, body);
    return data;
  },

  transferDevice: async (rowId: string, body: TransferRequest): Promise<DeviceResponse> => {
    const { data } = await api.post<DeviceResponse>(`${BASE}/${rowId}/transfer`, body);
    return data;
  },

  uploadMovementDocument: async (movementId: string, file: File): Promise<MovementResponse> => {
    const form = new FormData();
    form.append('file', file);
    const { data } = await api.post<MovementResponse>(
      `${ROOT}/movements/${movementId}/document`,
      form,
      { headers: { 'Content-Type': undefined } },
    );
    return data;
  },

  updateDevice: async (rowId: string, body: DeviceUpdate): Promise<DeviceResponse> => {
    const { data } = await api.patch<DeviceResponse>(`${BASE}/${rowId}`, body);
    return data;
  },
};
