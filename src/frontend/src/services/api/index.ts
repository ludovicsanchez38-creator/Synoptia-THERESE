/**
 * THÉRÈSE v2 - API Module Index
 *
 * Re-exports all API modules for convenient importing.
 * Sprint 2 - PERF-2.2: Modular API structure
 *
 * Usage:
 *   import { streamMessage, Contact, checkHealth } from '../services/api';
 *
 * Or import specific modules:
 *   import { streamMessage } from '../services/api/chat';
 *   import { Contact, listContacts } from '../services/api/memory';
 */

// Core - Base types, helpers, auth
export {
  API_BASE,
  initApiBase,
  getApiBase,
  initializeAuth,
  apiFetch,
  request,
  getSessionToken,
  ApiError,
  checkHealth,
  getStats,
  type HealthStatus,
  type Stats,
} from './core';

// Chat - Messaging and conversations
export {
  sendMessage,
  streamMessage,
  streamDeepResearch,
  previsualiserDossierProjet,
  listConversations,
  getConversation,
  createConversation,
  renameConversation,
  getConversationMessages,
  deleteConversation,
  retirerMessageSansReponse,
  exportConversation,
  type ChatMessage,
  type ChatRequest,
  type ChatResponse,
  type ExtractedContact,
  type ExtractedProject,
  type DetectedEntities,
  type StreamChunk,
  type ConversationResponse,
  type MessageResponse,
  type DeepResearchRequest,
  cancelGeneration,
  setConversationProject,
} from './chat';

// Memory - Contacts and projects
export {
  listContacts,
  getContact,
  createContact,
  updateContact,
  deleteContact,
  listContactsWithScope,
  deleteContactWithCascade,
  listProjects,
  getProject,
  lireLEnsembleDuProjet,
  createProject,
  updateProject,
  deleteProject,
  listProjectsWithScope,
  deleteProjectWithCascade,
  searchMemory,
  importVCFFile,
  ImportVcardRefuse,
  messageDEchecDImportVcard,
  exportVCFFile,
  downloadVCFFile,
  downloadContactsTableur,
  listerLesSeancesDuContact,
  fichesParAdresse,
  apercuImportContacts,
  importerContactsTableur,
  type ApercuImportContacts,
  type ResultatImportContacts,
  type LigneDImport,
  type VCFDownloadResult,
  type Contact,
  type Project,
  type EnsembleDuProjet,
  type FamilleListee,
  type ConversationDuProjet,
  type DocumentDuProjet,
  type TacheDuProjet,
  type ContactDuProjet,
  type MemoryScope,
  type ScopeFilter,
  type DeleteResponse,
} from './memory';

// Config - Settings, profile, LLM config
export {
  getPreferences,
  setPreference,
  getApiKeys,
  getApiKeysWithCorrupted,
  setApiKey,
  getProfile,
  setProfile,
  deleteProfile,
  importClaudeMd,
  getWorkingDirectory,
  setWorkingDirectory,
  getLLMConfig,
  setLLMConfig,
  clearLLMConfig,
  getConfigStats,
  getOllamaStatus,
  getSystemResources,
  getOnboardingStatus,
  completeOnboarding,
  getWebSearchStatus,
  setWebSearchEnabled,
  hasGroqKey,
  getThereseMd,
  saveThereseMd,
  adopterConsignes,
  preparerRetourConsignes,
  type NomFichierConsignes,
  type VueConsignes,
  type UserProfile,
  type RegimeTva,
  type UserProfileUpdate,
  type WorkingDirectory,
  type LLMProvider,
  type LLMConfig,
  type OllamaModel,
  type OllamaStatus,
  type SystemResources,
  type OnboardingStatus,
  type WebSearchStatus,
  type ApiKeysResult,
  verifierCle,
  ETATS_CLE_BLOQUANTS,
  type VerificationCle,
} from './config';

// Files - File management
export {
  listFiles,
  indexFile,
  getFile,
  getFileContent,
  deleteFile,
  uploadProjectFile,
  listProjectFiles,
  type FileMetadata,
} from './files';

// Skills - Document generation
export {
  listSkills,
  getSkillInfo,
  executeSkill,
  getSkillDownloadUrl,
  downloadSkillFile,
  getSkillInputSchema,
  type SkillInfo,
  type SkillExecuteRequest,
  type SkillExecuteResponse,
  type InputField,
  type SkillSchema,
} from './skills';

// Commands - User commands
export {
  listUserCommands,
  getUserCommand,
  createUserCommand,
  updateUserCommand,
  deleteUserCommand,
  type UserCommand,
  type CreateCommandRequest,
} from './commands';

// Voice - Transcription audio
export {
  transcribeAudio,
  synthesizeSpeech,
  type TranscriptionResponse,
} from './voice';

// Images - Génération d'images IA
export {
  generateImage,
  getImageStatus,
  getImageDownloadUrl,
  fetchImageObjectUrl,
  downloadGeneratedImage,
  listGeneratedImages,
  type ImageProvider,
  type ImageGenerateRequest,
  type ImageResponse,
  type ImageProviderStatus,
} from './images';

// Board - Décision stratégique
export {
  listAdvisors,
  getAdvisor,
  getFournisseursDuBoard,
  streamDeliberation,
  listBoardDecisions,
  getBoardDecision,
  deleteBoardDecision,
  type AdvisorRole,
  type AdvisorInfo,
  type BoardRequest,
  type FournisseursDuBoard,
  type ModeleDuBoard,
  type BoardDeliberationChunk,
  type BoardSynthesis,
  type BoardDecisionResponse,
} from './board';

// Calculators - Calculatrices business
export {
  calculateROI,
  calculateICE,
  calculateRICE,
  calculateNPV,
  calculateBreakEven,
  getCalculatorsHelp,
  type ROIResult,
  type ICEResult,
  type RICEResult,
  type NPVResult,
  type BreakEvenResult,
  type CalculatorInfo,
} from './calculators';

// MCP - Model Context Protocol
export {
  listMCPServers,
  createMCPServer,
  getMCPServer,
  lireAccesFichiers,
  updateMCPServer,
  deleteMCPServer,
  startMCPServer,
  stopMCPServer,
  restartMCPServer,
  listMCPTools,
  callMCPTool,
  getMCPStatus,
  listMCPPresets,
  checkMCPPresetRequirements,
  installMCPPreset,
  type MCPServerStatus,
  type MCPTool,
  type MCPServer,
  type MCPServerCreate,
  type MCPPreset,
  type MCPStatus,
  type MCPRequirementsCheck,
  type ToolCallResult,
} from './mcp';

// Performance - Métriques et optimisation
export {
  getPerformanceMetrics,
  getRecentMetrics,
  getConversationsCount,
  searchConversations,
  reindexConversations,
  getMemoryStats,
  triggerMemoryCleanup,
  getPowerSettings,
  updatePowerSettings,
  setBatterySaver,
  getPerformanceStatus,
  type PerformanceMetrics,
  type StreamingMetric,
  type MemoryStats,
  type PowerSettings,
  type SearchResult,
  type PerformanceStatus,
} from './performance';

// Personalisation - Templates et comportement
export {
  listPromptTemplates,
  createPromptTemplate,
  getPromptTemplate,
  updatePromptTemplate,
  deletePromptTemplate,
  getLLMBehavior,
  setLLMBehavior,
  getFeatureVisibility,
  setFeatureVisibility,
  getPersonalisationStatus,
  type PromptTemplate,
  type PromptTemplateCreate,
  type LLMBehaviorSettings,
  type FeatureVisibilitySettings,
  type PersonalisationStatus,
} from './personalisation';

// Escalation - Limites et coûts
export {
  estimateCost,
  getTokenPrices,
  getTokenLimits,
  setTokenLimits,
  checkTokenLimits,
  getDailyUsage,
  getMonthlyUsage,
  getUsageHistory,
  getUsageStats,
  checkUncertainty,
  getContextInfo,
  getEscalationStatus,
  type CostEstimate,
  type TokenPrice,
  type TokenLimits,
  type LimitCheckResult,
  type DailyUsage,
  type MonthlyUsage,
  type UsageRecord,
  type UsageStats,
  type UncertaintyResult,
  type ContextInfo,
  type EscalationStatus,
} from './escalation';

// Email - Gmail OAuth et messages
export {
  getEmailSetupStatus,
  validateEmailCredentials,
  generateEmailSetupGuide,
  initiateEmailOAuth,
  reauthorizeEmail,
  reconnecterMicrosoft,
  voirStatutMicrosoft,
  handleEmailOAuthCallback,
  getEmailAuthStatus,
  disconnectEmailAccount,
  listEmailMessages,
  getEmailMessage,
  sendEmail,
  createDraft,
  modifyEmailMessage,
  deleteEmailMessage,
  archiverEmailMessage,
  listEmailLabels,
  createEmailLabel,
  updateEmailLabel,
  deleteEmailLabel,
  classifyEmail,
  generateEmailResponse,
  generateNewEmail,
  updateEmailPriority,
  getEmailStats,
  setupSmtpAccount,
  testSmtpConnection,
  getEmailProviders,
  type EmailAccount,
  type EmailMessage,
  type EmailLabel,
  type OAuthFlowData,
  type SendEmailRequest,
  type SmtpSetupRequest,
  type EmailProviderConfig,
  type GoogleCredentials,
  type SetupStatus,
  type ValidationResult,
  type ValidateCredentialsResponse,
  type GenerateGuideResponse,
} from './email';

// Relances liées aux emails
export {
  listFollowUps,
  createFollowUp,
  updateFollowUp,
  deleteFollowUp,
  type EmailFollowUp,
  type FollowUpStatus,
  type CreateFollowUpRequest,
  type UpdateFollowUpRequest,
} from './follow-ups';

// Calendar - Google Calendar
export {
  listCalendars,
  choisirAgendaParDefaut,
  getCalendar,
  createCalendar,
  deleteCalendar,
  listEvents,
  getEvent,
  createEvent,
  updateEvent,
  deleteEvent,
  quickAddEvent,
  syncCalendar,
  getCalendarSyncStatus,
  importICSFile,
  exportICSFile,
  testCaldavConnection,
  setupCaldavCalendars,
  type CalDAVCredentials,
  type CalDAVTestResult,
  type Calendar,
  type CalendarEvent,
  type CreateEventRequest,
  type UpdateEventRequest,
  type CalendarSyncResponse,
} from './calendar';

// Tasks - Gestion de tâches
export {
  listTasks,
  PLAFOND_TACHES,
  getTask,
  createTask,
  updateTask,
  deleteTask,
  completeTask,
  uncompleteTask,
  type Task,
  type CreateTaskRequest,
  type UpdateTaskRequest,
} from './tasks';

// Invoices - Facturation
export {
  listInvoices,
  getInvoice,
  createInvoice,
  updateInvoice,
  deleteInvoice,
  markInvoicePaid,
  retirerVersement,
  generateInvoicePDF,
  sendInvoiceByEmail,
  convertDevisToInvoice,
  updateDevisStatus,
  getBillingProfileStatus,
  choisirPremierNumero,
  type Numerotation,
  type InvoiceLine,
  type Invoice,
  type InvoiceLineRequest,
  type CreateInvoiceRequest,
  type UpdateInvoiceRequest,
  type ConvertDevisRequest,
} from './invoices';

// CRM - Contact creation + push
export {
  createCRMContact,
  type CreateCRMContactRequest,
} from './crm';

// CRM Extended - Activities, deliverables, pipeline, sync
export {
  saveCRMGoogleCredentials,
  listActivities,
  createActivity,
  deleteActivity,
  listDeliverables,
  createDeliverable,
  updateDeliverable,
  deleteDeliverable,
  updateContactStage,
  recalculateContactScore,
  getPipelineStats,
  getCRMSyncConfig,
  setCRMSpreadsheetId,
  initiateCRMOAuth,
  handleCRMOAuthCallback,
  syncCRM,
  type ContactResponse,
  type ActivityResponse,
  type DeliverableResponse,
  type PipelineStats,
  type CRMSyncConfig,
  type CRMSyncStats,
  type CRMSyncResponse,
} from './crm-extended';

// Tools - Outils installés
export {
  listInstalledTools,
  installTool,
  getToolManifest,
  testTool,
  deleteTool,
  type InstalledTool,
  type ToolInput,
  type ToolInstallRequest,
  type ToolInstallResponse,
  type ToolTestResponse,
} from './tools';

// Agents - IA Embarqués (Atelier)
export {
  streamAgentRequest,
  listAgentTasks,
  getAgentTask,
  getTaskDiff,
  approveTask,
  rejectTask,
  rollbackTask,
  getAgentConfig,
  updateAgentConfig,
  getAgentStatus,
  type AgentId,
  type MissionPhase,
  type AgentStreamChunk,
  type AgentTaskResponse,
  type AgentTaskListResponse,
  type DiffFile,
  type DiffResponse,
  type AgentConfigResponse,
  type AgentStatusResponse,
} from './agents';

// Browser - Navigation web et automation
export {
  browserNavigate,
  browserAction,
  browserStatus,
  browserClose,
  type BrowserActionRequest,
  type BrowserActionResponse,
  type BrowserStatus,
} from './browser';

// RGPD - Conformité données personnelles
export {
  exportContactRGPD,
  anonymizeContact,
  renewContactConsent,
  updateContactRGPD,
  getRGPDStats,
  inferContactRGPD,
  type RGPDBaseLegale,
  type RGPDExportResponse,
  type RGPDAnonymizeResponse,
  type RGPDRenewConsentResponse,
  type RGPDStatsResponse,
  type RGPDInferResponse,
} from './rgpd';

// Données globales - portabilité, sauvegardes et droit à l'effacement
export {
  downloadAllData,
  listBackups,
  getBackupStatus,
  createBackup,
  restoreBackup,
  deleteBackup,
  deleteAllData,
  type BackupMetadata,
  type BackupStatus,
  type BackupCreateResponse,
  type RestoreBackupResponse,
  type DataExportResult,
} from './data';

// Notifications - Push in-app (US-004)
export {
  listNotifications,
  getUnreadCount,
  markNotificationRead,
  markAllNotificationsRead,
  generateNotifications,
  type AppNotification,
  type NotificationCount,
} from "./notifications";

// Dashboard - Tableau de bord Ma journée (US-005)
export {
  fetchTodayDashboard,
  type DashboardEvent,
  type DashboardTask,
  type DashboardInvoice,
  type DashboardProspect,
  type DashboardSummary,
  type TodayDashboard,
} from './dashboard';

// Prompts - Bibliothèque de prompts prêts à l'emploi
export {
  getPromptLibrary,
  searchPromptLibrary,
  type PromptItem,
  type PromptCategory,
  type PromptLibraryResponse,
  type PromptSearchResponse,
} from './prompts';

// Documents - Atelier documentaire (CRUD, trame, rédaction SSE, export)
export {
  createDocument,
  listDocuments,
  getDocument,
  deleteDocument,
  generateOutline,
  createSection,
  updateSection,
  reorderSections,
  draftSection,
  validateSection,
  listPistes,
  createPiste,
  updatePiste,
  exportDocument,
  downloadExportedDocument,
  ReorderConflictError,
  type DocumentStatus,
  type SectionStatus,
  type PisteStatus,
  type DocumentResponse,
  type DocumentSection,
  type DocumentPiste,
  type DocumentDetail,
  type DocumentCreateRequest,
  type SectionCreateRequest,
  type SectionUpdateRequest,
  type SectionsReorderItem,
  type PisteCreateRequest,
  type DraftRequest,
  type DraftStreamChunk,
  type DocumentExportResponse,
  type ReorderConflictBody,
} from './documents';

export {
  appliquerPlanSync,
  definirRacineSync,
  etatSync,
  journalSync,
  preparerPlanSync,
  retirerRacineSync,
} from './projectSync';
export type { SyncEtat, SyncOperation, SyncPlan } from './projectSync';

export { annulerTraitement, listerTraitements } from './processingTasks';
export type { Traitement } from './processingTasks';
