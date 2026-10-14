// Copy to a local .bicepparam file after foundation deployment, Key Vault
// secret creation, and immutable image push. Never put secret values here.
using './main.bicep'

param resourceGroupName = 'cortex-research-validation-rg'
param location = 'southeastasia'
param projectTag = 'cortex_research'
param environmentTag = 'validation'
param ownerTag = 'project-owner'
param costCenterTag = 'azure-student'
param expiresOnTag = '2026-12-31'

param budgetName = 'cortex-research-validation-budget'
param budgetAmount = 10
param budgetStartDate = '2026-08-28T00:00:00Z'
param budgetEndDate = '2026-12-31T23:59:59Z'
param budgetContactEmails = [
  'owner@example.com'
]

param deployWorkloads = true
param coreAppName = 'cortex-core'
param workerJobName = 'cortex-worker'
param migrationJobName = 'cortex-migrations'
param corsAllowedOrigins = [
  'https://cortex.example'
]
param reportAssetBucket = 'private-report-assets'

// Replace the zero digests with the exact digest returned by ACR. The
// template constructs image@sha256:<digest> and cannot deploy a tag.
param coreImageRepository = 'core-service'
param coreImageDigest = 'sha256:0000000000000000000000000000000000000000000000000000000000000000'
param workerImageRepository = 'compute-worker'
param workerImageDigest = 'sha256:0000000000000000000000000000000000000000000000000000000000000000'

// Keep both switches false until the owner has completed provider readiness
// and explicitly approves the live smoke gate.
param enableLiveProviders = false
param enableTranslator = false
param enableRankingProvider = false
param enableTranslationFallback = false
param keyVaultPurgeProtection = false

param translatorEndpoint = 'https://api.cognitive.microsofttranslator.com/'
param translatorSourceLanguage = 'en'
param translatorTargetLanguage = 'id'
param translatorVersion = 'azure-translator-v3'
param translatorMaxCharactersPerRun = 20000
param translatorMaxRequestsPerRun = 2
param translatorCostLimitMinorPerRun = 10
param providerCostLimitMinorPerRun = 200
param providerCostLimitMinorPerDay = 600
param llmMaxCallsPerRun = 30
param reportMaxAttemptsPerDay = 3
param reportAttemptTimeoutMinutes = 30
param reportRetryDelayHours = 4
param maxRepairCycles = 3
param maxWakeJobs = 5
param workerKedaPollingInterval = 15
param workerReplicaTimeoutSeconds = 2100
param workerCpu = '0.5'
param workerMemory = '1Gi'
param coreCpu = '0.25'
param coreMemory = '0.5Gi'
// This validation example is deliberately conservative. A production
// parameter file must make its own bounded, owner-approved selection.
param manualReportDailyQuota = 1
param logRetentionDays = 30
param logDailyIngestionCapGb = '0.1'
