import api from '@/core/services/client';
import type {
  DeviceCreate,
  DeviceResponse,
  DeviceUpdate,
  MovementResponse,
  TransferRequest,
} from '../types/assetInventory';

const BASE = '/iso-docs/asset-inventory/devices';

export const assetInventoryApi = {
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

  updateDevice: async (rowId: string, body: DeviceUpdate): Promise<DeviceResponse> => {
    const { data } = await api.patch<DeviceResponse>(`${BASE}/${rowId}`, body);
    return data;
  },
};
