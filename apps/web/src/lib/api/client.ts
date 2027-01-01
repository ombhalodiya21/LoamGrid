// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import createClient from "openapi-fetch";
import type { paths, components } from "./generated";
import { clientEnv } from "../env";
import {
  getInMemoryAccessToken,
  getRefreshInFlight,
  runDeduplicatedRefresh,
} from "../auth/token-store";

export { getRefreshInFlight, runDeduplicatedRefresh };

export type HealthResponse = components["schemas"]["HealthResponse"];
export type MethodologyResponse = components["schemas"]["MethodologyResponse"];
export type ErrorEnvelope = components["schemas"]["ErrorEnvelope"];
export type UserSummary = components["schemas"]["UserSummary"];
export type UserProfileResponse = components["schemas"]["UserProfileResponse"];
export type AuthTokenResponse = components["schemas"]["AuthTokenResponse"];
export type DemoWorkspaceResponse = components["schemas"]["DemoWorkspaceResponse"];
export type DemoParcel = components["schemas"]["DemoParcel"];
export type FarmRole = components["schemas"]["FarmRole"];
export type MembershipStatus = components["schemas"]["MembershipStatus"];
export type FarmLocationPoint = components["schemas"]["FarmLocationPoint"];
export type FarmQuotaLimits = components["schemas"]["FarmQuotaLimits"];
export type FarmQuotaStatusResponse = components["schemas"]["FarmQuotaStatusResponse"];
export type FarmSummary = components["schemas"]["FarmSummary"];
export type FarmListResponse = components["schemas"]["FarmListResponse"];
export type FarmMemberSummary = components["schemas"]["FarmMemberSummary"];
export type FarmMemberListResponse = components["schemas"]["FarmMemberListResponse"];
export type FarmInvitationSummary = components["schemas"]["FarmInvitationSummary"];
export type FarmInvitationListResponse = components["schemas"]["FarmInvitationListResponse"];
export type InvitationPreviewResponse = components["schemas"]["InvitationPreviewResponse"];
export type AcceptInvitationResponse = components["schemas"]["AcceptInvitationResponse"];
export type ArchiveFarmResponse = components["schemas"]["ArchiveFarmResponse"];
export type RemoveMemberResponse = components["schemas"]["RemoveMemberResponse"];
export type CropPresetSummary = components["schemas"]["CropPresetSummary"];
export type CropPresetListResponse = components["schemas"]["CropPresetListResponse"];
export type ParcelSummary = components["schemas"]["ParcelSummary"];
export type ParcelListResponse = components["schemas"]["ParcelListResponse"];
export type ParcelDetailResponse = components["schemas"]["ParcelDetailResponse"];
export type ArchiveParcelResponse = components["schemas"]["ArchiveParcelResponse"];
export type ImportParcelsResponse = components["schemas"]["ImportParcelsResponse"];
export type ImportFeatureError = components["schemas"]["ImportFeatureError"];
export type GeometryProvenance = components["schemas"]["GeometryProvenance"];
export type FarmFeatureSummary = components["schemas"]["FarmFeatureSummary"];
export type FarmFeatureListResponse = components["schemas"]["FarmFeatureListResponse"];
export type ArchiveFarmFeatureResponse = components["schemas"]["ArchiveFarmFeatureResponse"];
export type SeasonBrief = components["schemas"]["SeasonBrief"];
export type SeasonSummary = components["schemas"]["SeasonSummary"];
export type SeasonListResponse = components["schemas"]["SeasonListResponse"];
export type ArchiveSeasonResponse = components["schemas"]["ArchiveSeasonResponse"];
export type GeoJsonPoint = components["schemas"]["GeoJsonPoint"];
export type GeoJsonLineString = components["schemas"]["GeoJsonLineString"];
export type GeoJsonPolygon = components["schemas"]["GeoJsonPolygon"];
export type ParcelStatus = components["schemas"]["ParcelStatus"];
export type FarmFeatureCategory = components["schemas"]["FarmFeatureCategory"];
export type FeatureGeometryType = components["schemas"]["FeatureGeometryType"];
export type IrrigationMethod = components["schemas"]["IrrigationMethod"];
export type SeasonStatus = components["schemas"]["SeasonStatus"];
export type JobStatus = components["schemas"]["JobStatus"];
export type CircuitState = components["schemas"]["CircuitState"];
export type EnrichmentProvider = NonNullable<
  components["schemas"]["ParcelEnrichmentRefreshRequest"]["providers"]
>[number];
export type JobResponse = components["schemas"]["JobResponse"];
export type JobBrief = components["schemas"]["JobBrief"];
export type EnrichmentSummaryItem = components["schemas"]["EnrichmentSummaryItem"];
export type JobListResponse = components["schemas"]["JobListResponse"];
export type ParcelJobsResponse = components["schemas"]["ParcelJobsResponse"];
export type ParcelEnrichmentRefreshRequest = components["schemas"]["ParcelEnrichmentRefreshRequest"];
export type ParcelEnrichmentRefreshResponse = components["schemas"]["ParcelEnrichmentRefreshResponse"];
export type ProviderCircuitStatusItem = components["schemas"]["ProviderCircuitStatusItem"];
export type ProviderStatusListResponse = components["schemas"]["ProviderStatusListResponse"];
export type WeatherDailyItem = components["schemas"]["WeatherDailyItem"];
export type ParcelWeatherData = components["schemas"]["ParcelWeatherData"];
export type ParcelWeatherResponse = components["schemas"]["ProvenancedResponse_ParcelWeatherData_"];
export type SprayWindowHourItem = components["schemas"]["SprayWindowHourItem"];
export type SprayWindowsData = components["schemas"]["SprayWindowsData"];
export type SprayWindowsResponse = components["schemas"]["ProvenancedResponse_SprayWindowsData_"];
export type WaterBalanceDayItem = components["schemas"]["WaterBalanceDayItem"];
export type WaterBalanceData = components["schemas"]["WaterBalanceData"];
export type WaterBalanceResponse = components["schemas"]["ProvenancedResponse_WaterBalanceData_"];
export type GddDayItem = components["schemas"]["GddDayItem"];
export type GddData = components["schemas"]["GddData"];
export type GddResponse = components["schemas"]["ProvenancedResponse_GddData_"];
export type DiseaseRuleItem = components["schemas"]["DiseaseRuleItem"];
export type DiseaseScreeningData = components["schemas"]["DiseaseScreeningData"];
export type DiseaseScreeningResponse = components["schemas"]["ProvenancedResponse_DiseaseScreeningData_"];
export type SoilPropertyCode = components["schemas"]["SoilPropertyCode"];
export type SoilDepthInterval = components["schemas"]["SoilDepthInterval"];
export type SoilEstimateStatus = components["schemas"]["SoilEstimateStatus"];
export type SoilAnalyteCode = components["schemas"]["SoilAnalyteCode"];
export type SoilEstimateDepthItem = components["schemas"]["SoilEstimateDepthItem"];
export type SoilEstimatePropertySeries = components["schemas"]["SoilEstimatePropertySeries"];
export type SoilEstimatesData = components["schemas"]["SoilEstimatesData"];
export type SoilEstimatesResponse = components["schemas"]["ProvenancedResponse_SoilEstimatesData_"];
export type SoilLabResultItem = components["schemas"]["SoilLabResultItem"];
export type SoilLabResultInput = components["schemas"]["SoilLabResultInput"];
export type SoilSampleItem = components["schemas"]["SoilSampleItem"];
export type SoilSampleListData = components["schemas"]["SoilSampleListData"];
export type SoilSampleListResponse = components["schemas"]["ProvenancedResponse_SoilSampleListData_"];
export type SoilSampleResponse = components["schemas"]["ProvenancedResponse_SoilSampleItem_"];
export type CreateSoilSampleRequest = components["schemas"]["CreateSoilSampleRequest"];
export type UpdateSoilSampleRequest = components["schemas"]["UpdateSoilSampleRequest"];
export type CsvRowErrorItem = components["schemas"]["CsvRowErrorItem"];
export type ImportLabCsvData = components["schemas"]["ImportLabCsvData"];
export type ImportLabCsvResponse = components["schemas"]["ProvenancedResponse_ImportLabCsvData_"];
export type DepthAlignedDeltaItem = components["schemas"]["DepthAlignedDeltaItem"];
export type SoilComparisonResponse = components["schemas"]["SoilComparisonResponse"];
export type NutrientBalanceRequest = components["schemas"]["NutrientBalanceRequest"];
export type NutrientBalanceLineItem = components["schemas"]["NutrientBalanceLineItem"];
export type NutrientBalanceData = components["schemas"]["NutrientBalanceData"];
export type NutrientBalanceResponse = components["schemas"]["ProvenancedResponse_NutrientBalanceData_"];
export type SatelliteSceneStatus = components["schemas"]["SatelliteSceneStatus"];
export type SpectralIndexCode = components["schemas"]["SpectralIndexCode"];
export type IndexSummaryItem = components["schemas"]["IndexSummaryItem"];
export type RasterDeliveryDescriptor = components["schemas"]["RasterDeliveryDescriptor"];
export type SatelliteSceneItem = components["schemas"]["SatelliteSceneItem"];
export type SatelliteSceneListData = components["schemas"]["SatelliteSceneListData"];
export type SatelliteSceneListResponse = components["schemas"]["ProvenancedResponse_SatelliteSceneListData_"];
export type SatelliteSceneDetailData = components["schemas"]["SatelliteSceneDetailData"];
export type SatelliteSceneDetailResponse = components["schemas"]["ProvenancedResponse_SatelliteSceneDetailData_"];
export type SpectralTimeseriesPoint = components["schemas"]["SpectralTimeseriesPoint"];
export type SpectralTimeseriesData = components["schemas"]["SpectralTimeseriesData"];
export type SpectralTimeseriesResponse = components["schemas"]["ProvenancedResponse_SpectralTimeseriesData_"];
export type SpectralAnomalyItem = components["schemas"]["SpectralAnomalyItem"];
export type SpectralAnomaliesData = components["schemas"]["SpectralAnomaliesData"];
export type SpectralAnomaliesResponse = components["schemas"]["ProvenancedResponse_SpectralAnomaliesData_"];
export type DeviceType = components["schemas"]["DeviceType"];
export type DeviceStatus = components["schemas"]["DeviceStatus"];
export type SensorDataKind = components["schemas"]["SensorDataKind"];
export type SensorMetricCode = components["schemas"]["SensorMetricCode"];
export type DeviceItem = components["schemas"]["DeviceItem"];
export type DeviceCreatedResponse = components["schemas"]["DeviceCreatedResponse"];
export type RotateCredentialResponse = components["schemas"]["RotateCredentialResponse"];
export type DeviceListResponse = components["schemas"]["DeviceListResponse"];
export type ArchiveDeviceResponse = components["schemas"]["ArchiveDeviceResponse"];
export type ReadingInputItem = components["schemas"]["ReadingInputItem"];
export type SensorReadingItem = components["schemas"]["SensorReadingItem"];
export type IngestReadingsData = components["schemas"]["IngestReadingsData"];
export type IngestReadingsResponse = components["schemas"]["ProvenancedResponse_IngestReadingsData_"];
export type SimulateDeviceRequest = components["schemas"]["SimulateDeviceRequest"];
export type SimulateDeviceData = components["schemas"]["SimulateDeviceData"];
export type SimulateDeviceResponse = components["schemas"]["ProvenancedResponse_SimulateDeviceData_"];
export type TelemetrySeriesData = components["schemas"]["TelemetrySeriesData"];
export type ParcelSensorsResponse = components["schemas"]["ParcelSensorsResponse"];
export type WsTicketResponse = components["schemas"]["WsTicketResponse"];
export type ExportFormat = components["schemas"]["ExportFormat"];
export type ExportStatus = components["schemas"]["ExportStatus"];
export type ExportDomainCode = NonNullable<
  components["schemas"]["CreateResearchExportRequest"]["domains"]
>[number];
export type CreateResearchExportRequest = components["schemas"]["CreateResearchExportRequest"];
export type ResearchExportFilters = components["schemas"]["ResearchExportFilters"];
export type ResearchExportResponse = components["schemas"]["ResearchExportResponse"];
export type ResearchExportListResponse = components["schemas"]["ResearchExportListResponse"];
export type ResearchExportDownloadResponse = components["schemas"]["ResearchExportDownloadResponse"];
export type DeleteResearchExportResponse = components["schemas"]["DeleteResearchExportResponse"];
export type FieldEventCategory = components["schemas"]["FieldEventCategory"];
export type FieldEventSeverity = components["schemas"]["FieldEventSeverity"];
export type LocationSource = components["schemas"]["LocationSource"];
export type AttachmentStatus = components["schemas"]["AttachmentStatus"];
export type AttachmentItem = components["schemas"]["AttachmentItem"];
export type FieldEventItem = components["schemas"]["FieldEventItem"];
export type FieldEventListData = components["schemas"]["FieldEventListData"];
export type FieldEventListResponse = components["schemas"]["ProvenancedResponse_FieldEventListData_"];
export type FieldEventDetailResponse = components["schemas"]["ProvenancedResponse_FieldEventItem_"];
export type FieldEventMutationData = components["schemas"]["FieldEventMutationData"];
export type FieldEventMutationResponse = components["schemas"]["ProvenancedResponse_FieldEventMutationData_"];
export type CreateFieldEventRequest = components["schemas"]["CreateFieldEventRequest"];
export type UpdateFieldEventRequest = components["schemas"]["UpdateFieldEventRequest"];
export type ArchiveFieldEventResponse = components["schemas"]["ArchiveFieldEventResponse"];
export type PresignAttachmentRequest = components["schemas"]["PresignAttachmentRequest"];
export type PresignAttachmentResponse = components["schemas"]["PresignAttachmentResponse"];
export type AttachmentDownloadResponse = components["schemas"]["AttachmentDownloadResponse"];
export type DeleteAttachmentResponse = components["schemas"]["DeleteAttachmentResponse"];
export type InputCategory = components["schemas"]["InputCategory"];
export type MeasurementUnit = components["schemas"]["MeasurementUnit"];
export type OperationType = components["schemas"]["OperationType"];
export type CostCategory = components["schemas"]["CostCategory"];
export type ArchiveResourceResponse = components["schemas"]["ArchiveResourceResponse"];
export type InputCatalogItemSchema = components["schemas"]["InputCatalogItemSchema"];
export type InputCatalogListResponse = components["schemas"]["InputCatalogListResponse"];
export type CreateInputCatalogRequest = components["schemas"]["CreateInputCatalogRequest"];
export type UpdateInputCatalogRequest = components["schemas"]["UpdateInputCatalogRequest"];
export type InventoryLotSchema = components["schemas"]["InventoryLotSchema"];
export type InventoryLotListResponse = components["schemas"]["InventoryLotListResponse"];
export type CreateInventoryLotRequest = components["schemas"]["CreateInventoryLotRequest"];
export type UpdateInventoryLotRequest = components["schemas"]["UpdateInventoryLotRequest"];
export type ApplicationLogSchema = components["schemas"]["ApplicationLogSchema"];
export type ActivePhiAlertItem = components["schemas"]["ActivePhiAlertItem"];
export type ActiveReiAlertItem = components["schemas"]["ActiveReiAlertItem"];
export type LowStockLotAlertItem = components["schemas"]["LowStockLotAlertItem"];
export type ExpiringLotAlertItem = components["schemas"]["ExpiringLotAlertItem"];
export type OperationsAlertsSummary = components["schemas"]["OperationsAlertsSummary"];
export type ApplicationLogListData = components["schemas"]["ApplicationLogListData"];
export type ApplicationLogListResponse = components["schemas"]["ProvenancedResponse_ApplicationLogListData_"];
export type ApplicationLogResponse = components["schemas"]["ProvenancedResponse_ApplicationLogSchema_"];
export type CreateApplicationLogRequest = components["schemas"]["CreateApplicationLogRequest"];
export type AppliedNutrientsData = components["schemas"]["AppliedNutrientsData"];
export type AppliedNutrientsResponse = components["schemas"]["ProvenancedResponse_AppliedNutrientsData_"];
export type CostEntrySchema = components["schemas"]["CostEntrySchema"];
export type CostEntryListResponse = components["schemas"]["CostEntryListResponse"];
export type CreateCostEntryRequest = components["schemas"]["CreateCostEntryRequest"];
export type UpdateCostEntryRequest = components["schemas"]["UpdateCostEntryRequest"];
export type HarvestRecordSchema = components["schemas"]["HarvestRecordSchema"];
export type HarvestRecordListResponse = components["schemas"]["HarvestRecordListResponse"];
export type CreateHarvestRecordRequest = components["schemas"]["CreateHarvestRecordRequest"];
export type CurrencyEconomicsItem = components["schemas"]["CurrencyEconomicsItem"];
export type FarmEconomicsData = components["schemas"]["FarmEconomicsData"];
export type FarmEconomicsResponse = components["schemas"]["ProvenancedResponse_FarmEconomicsData_"];
export type AdvisorySeverity = components["schemas"]["AdvisorySeverity"];
export type AdvisoryStatus = components["schemas"]["AdvisoryStatus"];
export type TaskPriority = components["schemas"]["TaskPriority"];
export type TaskStatus = components["schemas"]["TaskStatus"];
export type DigestFrequency = components["schemas"]["DigestFrequency"];
export type AdvisorySchema = components["schemas"]["AdvisorySchema"];
export type AdvisoryListResponse = components["schemas"]["AdvisoryListResponse"];
export type EvaluateAdvisoriesRequest = components["schemas"]["EvaluateAdvisoriesRequest"];
export type EvaluateAdvisoriesResponse = components["schemas"]["EvaluateAdvisoriesResponse"];
export type UpdateAdvisoryRequest = components["schemas"]["UpdateAdvisoryRequest"];
export type ConvertAdvisoryToTaskRequest = components["schemas"]["ConvertAdvisoryToTaskRequest"];
export type FieldTaskSchema = components["schemas"]["FieldTaskSchema"];
export type FieldTaskListResponse = components["schemas"]["FieldTaskListResponse"];
export type CreateFieldTaskRequest = components["schemas"]["CreateFieldTaskRequest"];
export type UpdateFieldTaskRequest = components["schemas"]["UpdateFieldTaskRequest"];
export type ArchiveTaskResponse = components["schemas"]["ArchiveTaskResponse"];
export type NotificationPreferenceResponse = components["schemas"]["NotificationPreferenceResponse"];
export type UpdateNotificationPreferenceRequest = components["schemas"]["UpdateNotificationPreferenceRequest"];
export type TestDigestResponse = components["schemas"]["TestDigestResponse"];
export type CalibrationSource = components["schemas"]["CalibrationSource"];
export type CreateParcelCalibrationRequest = components["schemas"]["CreateParcelCalibrationRequest"];
export type ParcelCalibrationItem = components["schemas"]["ParcelCalibrationItem"];
export type EffectiveCalibrationSummary = components["schemas"]["EffectiveCalibrationSummary"];
export type ParcelCalibrationsData = components["schemas"]["ParcelCalibrationsData"];
export type ParcelCalibrationsResponse = components["schemas"]["ProvenancedResponse_ParcelCalibrationsData_"];
export type ParcelCalibrationMutationResponse = components["schemas"]["ProvenancedResponse_ParcelCalibrationItem_"];
export type ArchiveCalibrationResponse = components["schemas"]["ArchiveCalibrationResponse"];
export type ComparisonIndexCode = NonNullable<components["schemas"]["ParcelComparisonRequest"]["index_code"]>;
export type ParcelComparisonRequest = components["schemas"]["ParcelComparisonRequest"];
export type ComparisonCurrencyEconomicsItem = components["schemas"]["ComparisonCurrencyEconomicsItem"];
export type ComparisonSatellitePoint = components["schemas"]["ComparisonSatellitePoint"];
export type ComparisonDeficitPoint = components["schemas"]["ComparisonDeficitPoint"];
export type ComparisonParcelSummary = components["schemas"]["ComparisonParcelSummary"];
export type MultiParcelComparisonData = components["schemas"]["MultiParcelComparisonData"];
export type MultiParcelComparisonResponse = components["schemas"]["ProvenancedResponse_MultiParcelComparisonData_"];
export type ExperimentMetricCode = NonNullable<components["schemas"]["CreateResearchExperimentRequest"]["metrics"]>[number];
export type CreateResearchExperimentRequest = components["schemas"]["CreateResearchExperimentRequest"];
export type ResearchExperimentItem = components["schemas"]["ResearchExperimentItem"];
export type ResearchExperimentListResponse = components["schemas"]["ResearchExperimentListResponse"];
export type DeleteResearchExperimentResponse = components["schemas"]["DeleteResearchExperimentResponse"];
export type ZoneMapStatus = components["schemas"]["ZoneMapStatus"];
export type ZoneClusteringMethod = components["schemas"]["ZoneClusteringMethod"];
export type SourceSceneRef = components["schemas"]["SourceSceneRef"];
export type IndexStatSummary = components["schemas"]["IndexStatSummary"];
export type GeoJsonMultiPolygon = components["schemas"]["GeoJsonMultiPolygon"];
export type ZoneGeoJsonFeatureProperties = components["schemas"]["ZoneGeoJsonFeatureProperties"];
export type ZoneGeoJsonFeature = components["schemas"]["ZoneGeoJsonFeature"];
export type ZoneGeoJsonFeatureCollection = components["schemas"]["ZoneGeoJsonFeatureCollection"];
export type ManagementZoneItem = components["schemas"]["ManagementZoneItem"];
export type ZoneMapSummaryItem = components["schemas"]["ZoneMapSummaryItem"];
export type CreateZoneMapRequest = components["schemas"]["CreateZoneMapRequest"];
export type UpdateZoneMapRequest = components["schemas"]["UpdateZoneMapRequest"];
export type UpdateManagementZoneRequest = components["schemas"]["UpdateManagementZoneRequest"];
export type MergeZonesRequest = components["schemas"]["MergeZonesRequest"];
export type ZoneMapCreateData = components["schemas"]["ZoneMapCreateData"];
export type ZoneMapCreateResponse = components["schemas"]["ProvenancedResponse_ZoneMapCreateData_"];
export type ZoneMapListData = components["schemas"]["ZoneMapListData"];
export type ZoneMapListResponse = components["schemas"]["ProvenancedResponse_ZoneMapListData_"];
export type ZoneMapDetailData = components["schemas"]["ZoneMapDetailData"];
export type ZoneMapDetailResponse = components["schemas"]["ProvenancedResponse_ZoneMapDetailData_"];
export type ArchiveZoneMapResponse = components["schemas"]["ArchiveZoneMapResponse"];
export type VraOperationType = components["schemas"]["VraOperationType"];
export type VraRateUnit = components["schemas"]["VraRateUnit"];
export type VraExportFormat = components["schemas"]["VraExportFormat"];
export type VraPrescriptionStatus = components["schemas"]["VraPrescriptionStatus"];
export type VraZoneRateInput = components["schemas"]["VraZoneRateInput"];
export type VraZoneRateUpdateInput = components["schemas"]["VraZoneRateUpdateInput"];
export type CreateVraPrescriptionRequest = components["schemas"]["CreateVraPrescriptionRequest"];
export type UpdateVraPrescriptionRequest = components["schemas"]["UpdateVraPrescriptionRequest"];
export type ExportVraPrescriptionRequest = components["schemas"]["ExportVraPrescriptionRequest"];
export type CurrencyEstimatedCostItem = components["schemas"]["CurrencyEstimatedCostItem"];
export type VraInventorySanityItem = components["schemas"]["VraInventorySanityItem"];
export type VraZoneRateItem = components["schemas"]["VraZoneRateItem"];
export type VraRateGeoJsonFeatureProperties = components["schemas"]["VraRateGeoJsonFeatureProperties"];
export type VraRateGeoJsonFeature = components["schemas"]["VraRateGeoJsonFeature"];
export type VraRateGeoJsonFeatureCollection = components["schemas"]["VraRateGeoJsonFeatureCollection"];
export type VraPrescriptionSummaryItem = components["schemas"]["VraPrescriptionSummaryItem"];
export type VraPrescriptionListData = components["schemas"]["VraPrescriptionListData"];
export type VraPrescriptionListResponse = components["schemas"]["ProvenancedResponse_VraPrescriptionListData_"];
export type VraPrescriptionDetailData = components["schemas"]["VraPrescriptionDetailData"];
export type VraPrescriptionDetailResponse = components["schemas"]["ProvenancedResponse_VraPrescriptionDetailData_"];
export type VraInventoryCheckResponse = components["schemas"]["ProvenancedResponse_VraInventorySanityItem_"];
export type VraPrescriptionExportData = components["schemas"]["VraPrescriptionExportData"];
export type VraPrescriptionExportResponse = components["schemas"]["ProvenancedResponse_VraPrescriptionExportData_"];
export type VraPrescriptionDownloadResponse = components["schemas"]["VraPrescriptionDownloadResponse"];
export type ArchiveVraPrescriptionResponse = components["schemas"]["ArchiveVraPrescriptionResponse"];
export type MqttPayloadProfile = components["schemas"]["MqttPayloadProfile"];
export type MqttIngestStatus = components["schemas"]["MqttIngestStatus"];
export type UpdateDeviceMqttRequest = components["schemas"]["UpdateDeviceMqttRequest"];
export type DeviceMqttConfigResponse = components["schemas"]["DeviceMqttConfigResponse"];
export type MqttWebhookResponse = components["schemas"]["MqttWebhookResponse"];
export type MqttIngestLogItem = components["schemas"]["MqttIngestLogItem"];
export type MqttIngestLogSummary24h = components["schemas"]["MqttIngestLogSummary24h"];
export type FarmMqttLogsResponse = components["schemas"]["FarmMqttLogsResponse"];
export type BenchmarkMetricCode = components["schemas"]["BenchmarkMetricCode"];
export type BenchmarkOptInResponse = components["schemas"]["BenchmarkOptInResponse"];
export type UpdateBenchmarkOptInRequest = components["schemas"]["UpdateBenchmarkOptInRequest"];
export type BenchmarkOptInMutationResponse = components["schemas"]["BenchmarkOptInMutationResponse"];
export type RevokeBenchmarkOptInResponse = components["schemas"]["RevokeBenchmarkOptInResponse"];
export type BenchmarkCohortOptionItem = components["schemas"]["BenchmarkCohortOptionItem"];
export type BenchmarkCohortsListResponse = components["schemas"]["BenchmarkCohortsListResponse"];
export type BenchmarkMetricComparisonItem = components["schemas"]["BenchmarkMetricComparisonItem"];
export type BenchmarkCompareData = components["schemas"]["BenchmarkCompareData"];
export type BenchmarkCompareResponse = components["schemas"]["ProvenancedResponse_BenchmarkCompareData_"];
export type RefreshBenchmarksResponse = components["schemas"]["RefreshBenchmarksResponse"];
export type CropRotationFamily = components["schemas"]["CropRotationFamily"];
export type RollupCalibrationStatus = components["schemas"]["RollupCalibrationStatus"];
export type RollupCurrencyEconomicsItem = components["schemas"]["RollupCurrencyEconomicsItem"];
export type YoyDeltaItem = components["schemas"]["YoyDeltaItem"];
export type YearlyCurrencySeriesItem = components["schemas"]["YearlyCurrencySeriesItem"];
export type ParcelSeasonRollupItem = components["schemas"]["ParcelSeasonRollupItem"];
export type YearlyFarmSeriesPoint = components["schemas"]["YearlyFarmSeriesPoint"];
export type CropOptionItem = components["schemas"]["CropOptionItem"];
export type RotationStreakItem = components["schemas"]["RotationStreakItem"];
export type ParcelRotationSummarySchema = components["schemas"]["ParcelRotationSummarySchema"];
export type MultiSeasonAnalyticsData = components["schemas"]["MultiSeasonAnalyticsData"];
export type MultiSeasonAnalyticsResponse = components["schemas"]["ProvenancedResponse_MultiSeasonAnalyticsData_"];
export type RotationCellItem = components["schemas"]["RotationCellItem"];
export type ParcelRotationRow = components["schemas"]["ParcelRotationRow"];
export type CropRotationMatrixData = components["schemas"]["CropRotationMatrixData"];
export type CropRotationMatrixResponse = components["schemas"]["ProvenancedResponse_CropRotationMatrixData_"];
export type RefreshAnalyticsRequest = components["schemas"]["RefreshAnalyticsRequest"];
export type RefreshAnalyticsResponse = components["schemas"]["RefreshAnalyticsResponse"];

export class ApiRequestError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;

  constructor(
    message: string,
    status: number,
    code = "request_failed",
    requestId: string | null = null,
  ) {
    super(message);
    this.name = "ApiRequestError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

const MUTATING_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

function buildAuthorizedRequest(
  baseRequest: Request,
  token: string | null,
  isRetry: boolean,
): Request {
  const headers = new Headers(baseRequest.headers);
  if (MUTATING_METHODS.has(baseRequest.method.toUpperCase()) && !headers.has("X-LoamGrid-CSRF")) {
    headers.set("X-LoamGrid-CSRF", "1");
  }
  if (token && (!headers.has("Authorization") || isRetry)) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  return new Request(baseRequest, { headers });
}

async function authAwareFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  const originalReq = input instanceof Request ? input : new Request(input, init);
  const url = originalReq.url;
  const isAuthBypass =
    url.includes("/api/v1/auth/login") ||
    url.includes("/api/v1/auth/refresh") ||
    url.includes("/api/v1/auth/register") ||
    url.includes("/api/v1/auth/logout") ||
    url.includes("/api/v1/auth/verify") ||
    url.includes("/api/v1/auth/password/");

  const token = getInMemoryAccessToken();
  const primaryReq = buildAuthorizedRequest(originalReq, token, false);
  const retryTemplate = !isAuthBypass ? primaryReq.clone() : null;

  const response = await globalThis.fetch(primaryReq);

  if (response.status === 401 && retryTemplate !== null) {
    let requestOrigin = clientEnv.NEXT_PUBLIC_API_BASE_URL;
    try {
      requestOrigin = new URL(originalReq.url).origin;
    } catch {
      // Fall back to configured API base URL for relative URLs.
    }
    const refreshedToken = await runDeduplicatedRefresh(requestOrigin);
    if (refreshedToken) {
      const retryReq = buildAuthorizedRequest(retryTemplate, refreshedToken, true);
      return globalThis.fetch(retryReq);
    }
  }

  return response;
}

export function createApiClient(baseUrl: string = clientEnv.NEXT_PUBLIC_API_BASE_URL) {
  return createClient<paths>({
    baseUrl: baseUrl.replace(/\/+$/, ""),
    credentials: "include",
    fetch: authAwareFetch,
  });
}

export const apiClient = createApiClient();

export interface ColdWakeOptions {
  coldWakeDelayMs?: number;
  onColdWake?: (isWaking: boolean) => void;
  signal?: AbortSignal;
}

/**
 * Execute an API call while surfacing a cold-wake indicator if the control plane
 * takes longer than `coldWakeDelayMs` (default 3,000 ms for Render free-tier wakes).
 * Cleans up the timer immediately on completion or `AbortSignal` cancellation.
 */
export async function withColdWakeIndicator<T>(
  operation: () => Promise<T>,
  options: ColdWakeOptions = {},
): Promise<T> {
  const delayMs = options.coldWakeDelayMs ?? 3000;
  const signal = options.signal;
  let timerTriggered = false;
  let settled = false;

  const timer =
    signal?.aborted
      ? null
      : setTimeout(() => {
          if (settled || signal?.aborted) return;
          timerTriggered = true;
          options.onColdWake?.(true);
        }, delayMs);

  const handleAbort = () => {
    if (timer !== null) {
      clearTimeout(timer);
    }
  };
  signal?.addEventListener("abort", handleAbort, { once: true });

  try {
    return await operation();
  } finally {
    settled = true;
    if (timer !== null) {
      clearTimeout(timer);
    }
    signal?.removeEventListener("abort", handleAbort);
    if (timerTriggered && !signal?.aborted) {
      options.onColdWake?.(false);
    }
  }
}

export function extractErrorMessage(error: unknown, fallback: string): string {
  if (error && typeof error === "object" && "error" in error) {
    const envelope = error as Partial<ErrorEnvelope>;
    if (envelope.error?.message) {
      const reqPart = envelope.error.request_id ? ` (request_id: ${envelope.error.request_id})` : "";
      return `${envelope.error.message}${reqPart}`;
    }
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return fallback;
}

export function extractErrorCode(error: unknown): string | null {
  if (error && typeof error === "object" && "error" in error) {
    const envelope = error as Partial<ErrorEnvelope>;
    if (envelope.error?.code) {
      return envelope.error.code;
    }
  }
  return null;
}
