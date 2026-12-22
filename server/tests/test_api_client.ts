import type {
  ImportCreatedResponseDto as HandoffCreated,
  ResourceWithMetadataDto as HandoffResource,
  KlirosApi as HandoffApi,
  FlagReportDto as HandoffFlagReport,
  FlagReportReviewDto as HandoffFlagReportReview,
  FlagReportsResponseDto,
  FlagReportResponseDto,
  ResolveFlagReportRequestDto,
  ResourceDto as HandoffResourceDto,
  ResourceStatusDto,
  ImportCheckResponseDto,
  ModerationFlagDto,
  ModerationQueueItemDto,
  WorkDto,
} from "../.specs/api-client";
import type {
  ImportCreatedResponseDto as FrontendCreated,
  ResourceWithMetadataDto as FrontendResource,
  KlirosApi as FrontendApi,
  FlagReportDto as FrontendFlagReport,
  FlagReportReviewDto as FrontendFlagReportReview,
  ResourceDto as FrontendResourceDto,
  WorkDto as FrontendWorkDto,
} from "../../frontend/src/types/api-client";

type Assert<T extends true> = T;
type Equal<A, B> =
  (<T>() => T extends A ? 1 : 2) extends (<T>() => T extends B ? 1 : 2) ? true : false;
type CreatedFields = "status" | "upload" | "matches" | "debug" | "errors";

export type UserLookupContractAssertions = [
  Assert<Equal<Parameters<HandoffApi["getProfile"]>[0], number | string>>,
  Assert<Equal<Parameters<FrontendApi["getProfile"]>[0], number | string>>,
  Assert<Equal<Parameters<HandoffApi["updateUserType"]>[0], number | string>>,
  Assert<Equal<Parameters<FrontendApi["updateUserType"]>[0], number | string>>,
];

export type ImportCreatedContractAssertions = [
  Assert<Equal<keyof HandoffCreated, CreatedFields>>,
  Assert<Equal<HandoffCreated["upload"], HandoffResource>>,
  Assert<Equal<keyof FrontendCreated, CreatedFields>>,
  Assert<Equal<FrontendCreated["upload"], FrontendResource>>,
];

export type FlagReportContractAssertions = [
  Assert<Equal<HandoffFlagReport, FrontendFlagReport>>,
  Assert<Equal<HandoffFlagReportReview, FrontendFlagReportReview>>,
  Assert<Equal<HandoffFlagReport["UserID"], number | null>>,
  Assert<Equal<ReturnType<HandoffApi["reportResource"]>, Promise<{ flag_report_id: number }>>>,
  Assert<Equal<Parameters<FrontendApi["getFlagReports"]>[0], "pending" | "resolved" | undefined>>,
  Assert<Equal<ReturnType<FrontendApi["getFlagReports"]>, Promise<FlagReportsResponseDto>>>,
  Assert<Equal<Parameters<HandoffApi["saveFlagReportNotes"]>[1], { resolution_notes: string }>>,
  Assert<Equal<ReturnType<FrontendApi["saveFlagReportNotes"]>, Promise<FlagReportResponseDto>>>,
  Assert<Equal<Parameters<HandoffApi["resolveFlagReport"]>[1], ResolveFlagReportRequestDto>>,
  Assert<Equal<ResolveFlagReportRequestDto["is_sustained"], boolean>>,
];

export type ResourceStatusContractAssertions = [
  Assert<Equal<HandoffResourceDto, FrontendResourceDto>>,
  Assert<Equal<HandoffResourceDto["Status"], ResourceStatusDto>>,
  Assert<Equal<HandoffResourceDto["UploadDate"], string>>,
  Assert<Equal<ResourceStatusDto, "unmoderated" | "approved" | "rejected" | "replaced" | "deleted">>,
  Assert<Equal<Extract<keyof HandoffResourceDto, "GroupID" | "Reviewed" | "Public" | "Deleted">, never>>,
  Assert<Equal<ImportCheckResponseDto["status"], "created" | "duplicate">>,
];

export type LoginAndModerationContractAssertions = [
  Assert<Equal<Parameters<HandoffApi["login"]>[0], { email: string }>>,
  Assert<Equal<ModerationFlagDto["code"], "not_sheet_music" | "near_duplicate" | "no_text" | "title_match">>,
  Assert<Equal<ModerationQueueItemDto["work"], WorkDto | null>>,
  Assert<Equal<WorkDto, FrontendWorkDto>>,
  Assert<Equal<Parameters<FrontendApi["linkResourceWork"]>[1], { work_id: number | null }>>,
];