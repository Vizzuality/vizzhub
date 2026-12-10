import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
  type UseMutationResult,
  type UseQueryResult,
} from '@tanstack/react-query';
import { queryKeys } from '@/core/hooks/queryKeys';
import { assetInventoryApi } from '../services/assetInventory';
import type {
  DeviceCreate,
  DeviceResponse,
  DeviceUpdate,
  MovementResponse,
  TransferRequest,
} from '../types/assetInventory';

export interface TransferVariables {
  rowId: string;
  body: TransferRequest;
}

export interface UploadDocumentVariables {
  movementId: string;
  file: File;
}

export interface UpdateDeviceVariables {
  rowId: string;
  body: DeviceUpdate;
}

function invalidateInventory(queryClient: QueryClient): void {
  // Device history keys sit under assetDevices, so this refreshes every open history too.
  queryClient.invalidateQueries({ queryKey: queryKeys.isoDocs.assetDevices });
  // Both managed registries change on every write, whichever node is showing them.
  queryClient.invalidateQueries({ queryKey: queryKeys.isoDocs.registryRowsAll });
}

export function useDevices(): UseQueryResult<DeviceResponse[]> {
  return useQuery({
    queryKey: queryKeys.isoDocs.assetDevices,
    queryFn: assetInventoryApi.listDevices,
    placeholderData: keepPreviousData,
  });
}

export function useAssetPeople(): UseQueryResult<string[]> {
  return useQuery({
    queryKey: queryKeys.isoDocs.assetPeople,
    queryFn: assetInventoryApi.listPeople,
  });
}

export function useDeviceHistory(rowId: string | null): UseQueryResult<MovementResponse[]> {
  return useQuery({
    queryKey: queryKeys.isoDocs.assetDeviceHistory(rowId ?? ''),
    queryFn: () => assetInventoryApi.getHistory(rowId as string),
    enabled: !!rowId,
  });
}

export function useCreateDevice(): UseMutationResult<DeviceResponse, Error, DeviceCreate> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: DeviceCreate) => assetInventoryApi.createDevice(body),
    onSuccess: () => invalidateInventory(queryClient),
  });
}

export function useTransferDevice(): UseMutationResult<
  DeviceResponse,
  Error,
  TransferVariables
> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ rowId, body }: TransferVariables) =>
      assetInventoryApi.transferDevice(rowId, body),
    onSuccess: () => invalidateInventory(queryClient),
  });
}

export function useUpdateDevice(): UseMutationResult<
  DeviceResponse,
  Error,
  UpdateDeviceVariables
> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ rowId, body }: UpdateDeviceVariables) =>
      assetInventoryApi.updateDevice(rowId, body),
    onSuccess: () => invalidateInventory(queryClient),
  });
}

export function useUploadMovementDocument(): UseMutationResult<
  MovementResponse,
  Error,
  UploadDocumentVariables
> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ movementId, file }: UploadDocumentVariables) =>
      assetInventoryApi.uploadMovementDocument(movementId, file),
    onSuccess: () => invalidateInventory(queryClient),
  });
}
