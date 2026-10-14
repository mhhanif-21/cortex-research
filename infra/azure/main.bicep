targetScope = 'subscription'

// Subscription entrypoint for the Cortex Research Azure baseline.
// This file creates the resource group and cost budget, then delegates the
// resource and workload boundaries to resource-group-scoped modules. Secret
// values are deliberately never accepted as parameters.

@description('Resource group that owns the Cortex Research validation or production runtime.')
param resourceGroupName string

@description('Azure region for the runtime topology. The selected region must be allowed by the active subscription policy.')
param location string = 'southeastasia'

@description('Project tag used by cost and cleanup queries.')
param projectTag string = 'cortex_research'

@description('Environment tag. Keep validation as the default until production is explicitly approved.')
param environmentTag string = 'validation'

@description('Owner tag used for operational accountability.')
param ownerTag string

@description('Cost center tag used by budget and cleanup queries.')
param costCenterTag string = 'azure-student'

@description('Expiry/review date tag in YYYY-MM-DD format. Do not use an unbounded validation resource.')
param expiresOnTag string

@description('Subscription budget name scoped to the resource group filter.')
param budgetName string = 'cortex-research-budget'

@description('Monthly budget amount in the subscription billing currency. This is an alert boundary, not a billing hard stop.')
param budgetAmount int

@description('Budget period start in ISO-8601 format.')
param budgetStartDate string

@description('Budget period end in ISO-8601 format.')
param budgetEndDate string

@description('Owner email addresses receiving budget alerts. At least one is required by Azure Cost Management.')
param budgetContactEmails array

// Workload and foundation parameters are kept at the entrypoint so one
// parameter file can reproduce the same named topology without secret values.
@description('Whether to create the Core Container App and Worker Job. Keep false for the foundation deployment.')
param deployWorkloads bool = false

@description('Core Container App name.')
param coreAppName string = 'cortex-core'

@description('Existing healthy Core revision that retains ingress traffic during a blue-green rollout. Leave empty only for the first deployment.')
param rollbackCoreRevisionName string = ''

@description('Worker Container Apps Job name.')
param workerJobName string = 'cortex-worker'

@description('Manual Alembic migration Job name. The Job is never started by deployment.')
param migrationJobName string = 'cortex-migrations'

@description('One-time owner profile bootstrap Job name.')
param ownerBootstrapJobName string = 'cortex-owner-bootstrap'

@description('Creates the bounded owner bootstrap Job. Keep false except during the F134-T03 production bootstrap.')
param deployOwnerBootstrapJob bool = false

@description('Allowed browser origins for Core CORS; provide explicit HTTP(S) origins per environment.')
param corsAllowedOrigins array = []

@description('Private Supabase Storage bucket used by report assets.')
param reportAssetBucket string = 'private-report-assets'

@description('Core repository name inside the provisioned ACR.')
param coreImageRepository string = 'core-service'

@description('Core image SHA-256 digest. The workload module always constructs an ACR image@digest reference.')
@minLength(71)
@maxLength(71)
param coreImageDigest string = 'sha256:0000000000000000000000000000000000000000000000000000000000000000'

@description('One-time owner bootstrap image digest. Must be the verified F134-T03 Core image when the Job is enabled.')
@minLength(71)
@maxLength(71)
param ownerBootstrapImageDigest string = 'sha256:0000000000000000000000000000000000000000000000000000000000000000'

@description('Worker repository name inside the provisioned ACR.')
param workerImageRepository string = 'compute-worker'

@description('Worker image SHA-256 digest. The workload module always constructs an ACR image@digest reference.')
@minLength(71)
@maxLength(71)
param workerImageDigest string = 'sha256:0000000000000000000000000000000000000000000000000000000000000000'

@description('Enables the explicitly approved live provider path in the Worker.')
param enableLiveProviders bool = false

@description('Enables Azure Translator in the Worker after provider readiness is confirmed.')
param enableTranslator bool = false

@description('Enables a live ranking provider. Keep false until the approved Groq adapter and secret mapping exist.')
param enableRankingProvider bool = false

@description('Enables the bounded LLM translation fallback. Keep false unless its provider and quota are explicitly approved.')
param enableTranslationFallback bool = false

@description('Enables Key Vault purge protection for production retention safety.')
param keyVaultPurgeProtection bool = false

@description('Azure Translator endpoint. The key remains in Key Vault.')
param translatorEndpoint string = 'https://api.cognitive.microsofttranslator.com/'

@description('Azure Translator source language.')
param translatorSourceLanguage string = 'en'

@description('Azure Translator target language.')
param translatorTargetLanguage string = 'id'

@description('Azure Translator version label used for cache identity.')
param translatorVersion string = 'azure-translator-v3'

@description('Per-run Azure Translator character quota.')
param translatorMaxCharactersPerRun int = 20000

@description('Per-run Azure Translator request quota.')
param translatorMaxRequestsPerRun int = 2

@description('Per-run Azure Translator cost cap in the application minor unit.')
param translatorCostLimitMinorPerRun int = 10

@description('Per-run provider cost cap in the application minor unit.')
param providerCostLimitMinorPerRun int = 200

@description('Per-day provider cost cap in the application minor unit.')
param providerCostLimitMinorPerDay int = 600

@description('Maximum LLM calls for one report attempt.')
param llmMaxCallsPerRun int = 30

@description('Maximum report attempts allowed on the same day.')
param reportMaxAttemptsPerDay int = 3

@description('Report attempt timeout in minutes.')
param reportAttemptTimeoutMinutes int = 30

@description('Retry spacing in hours.')
param reportRetryDelayHours int = 4

@description('Maximum targeted repair cycles.')
param maxRepairCycles int = 3

@description('Maximum jobs claimed by one Worker Job invocation.')
param maxWakeJobs int = 5

@description('KEDA polling interval in seconds for the Worker Job event trigger.')
@minValue(10)
@maxValue(120)
param workerKedaPollingInterval int = 15

@description('Worker Job replica timeout in seconds, including finalization reserve.')
param workerReplicaTimeoutSeconds int = 2100

@description('Worker Job CPU profile.')
param workerCpu string = '0.5'

@description('Worker Job memory profile.')
param workerMemory string = '1Gi'

@description('Core CPU profile.')
param coreCpu string = '0.25'

@description('Core memory profile.')
param coreMemory string = '0.5Gi'

@minValue(1)
@maxValue(100)
@description('Bounded manual Arxiv report submissions allowed per owner per day. This is non-secret runtime policy and must be selected explicitly for every deployment.')
param manualReportDailyQuota int

@description('Log Analytics retention in days.')
param logRetentionDays int = 30

@description('Log Analytics daily ingestion cap in GB. This value is also recorded in the resource tags and must be verified in Azure after deployment.')
param logDailyIngestionCapGb string = '0.1'

@description('Optional existing Container Apps Environment resource ID. When set, foundation uses it without modifying its configuration.')
param existingContainerAppsEnvironmentId string = ''

var tags = {
  project: projectTag
  environment: environmentTag
  owner: ownerTag
  cost_center: costCenterTag
  expires_on: expiresOnTag
}
var normalizedResourceGroupName = toLower(replace(resourceGroupName, '-', ''))
var deploymentNameSuffix = toLower(uniqueString(subscription().id, resourceGroupName))
// Azure resource-name limits differ. Keep generated names deterministic,
// globally unique where required, and within the strictest limits.
var generatedAcrName = '${take(normalizedResourceGroupName, 40)}acr${take(deploymentNameSuffix, 7)}'
var generatedLogAnalyticsName = '${take(normalizedResourceGroupName, 55)}-logs'
var generatedKeyVaultName = '${take(normalizedResourceGroupName, 14)}kv${take(deploymentNameSuffix, 8)}'
var generatedContainerAppsEnvironmentName = '${take(normalizedResourceGroupName, 20)}aca'

resource resourceGroup 'Microsoft.Resources/resourceGroups@2024-03-01' = {
  name: resourceGroupName
  location: location
  tags: union(tags, {
    log_ingestion_cap_gb: logDailyIngestionCapGb
  })
}

// Azure budgets notify and expose spend; they do not automatically stop all
// consumption. Application/provider fail-closed guards remain mandatory.
module budget 'modules/budget.bicep' = {
  name: 'cortex-budget-${uniqueString(resourceGroup.id)}'
  scope: resourceGroup
  params: {
    budgetName: budgetName
    budgetAmount: budgetAmount
    budgetStartDate: budgetStartDate
    budgetEndDate: budgetEndDate
    budgetContactEmails: budgetContactEmails
  }
}

module foundation 'modules/foundation.bicep' = {
  name: 'cortex-foundation-${uniqueString(resourceGroup.id)}'
  scope: resourceGroup
  params: {
    location: location
    tags: tags
    acrName: generatedAcrName
    logAnalyticsWorkspaceName: generatedLogAnalyticsName
    keyVaultName: generatedKeyVaultName
    existingContainerAppsEnvironmentId: existingContainerAppsEnvironmentId
    coreIdentityName: '${toLower(resourceGroupName)}-core-mi'
    workerIdentityName: '${toLower(resourceGroupName)}-worker-mi'
    acrPullIdentityName: '${toLower(resourceGroupName)}-acr-mi'
    logRetentionDays: logRetentionDays
    logDailyIngestionCapGb: logDailyIngestionCapGb
    enablePurgeProtection: keyVaultPurgeProtection
  }
}

module containerAppsEnvironment 'modules/container_apps_environment.bicep' = if (empty(existingContainerAppsEnvironmentId)) {
  name: 'cortex-environment-${uniqueString(resourceGroup.id)}'
  scope: resourceGroup
  params: {
    location: location
    tags: tags
    environmentName: generatedContainerAppsEnvironmentName
    logAnalyticsWorkspaceId: foundation.outputs.logAnalyticsId
    logAnalyticsCustomerId: foundation.outputs.logAnalyticsCustomerId
  }
}

var containerAppsEnvironmentId = empty(existingContainerAppsEnvironmentId)
  ? containerAppsEnvironment!.outputs.environmentId
  : existingContainerAppsEnvironmentId

module workloads 'modules/workloads.bicep' = {
  name: 'cortex-workloads-${uniqueString(resourceGroup.id)}'
  scope: resourceGroup
  params: {
    location: location
    tags: tags
    deployWorkloads: deployWorkloads
    coreAppName: coreAppName
    rollbackCoreRevisionName: rollbackCoreRevisionName
    workerJobName: workerJobName
    migrationJobName: migrationJobName
    ownerBootstrapJobName: ownerBootstrapJobName
    deployOwnerBootstrapJob: deployOwnerBootstrapJob
    corsAllowedOrigins: corsAllowedOrigins
    reportAssetBucket: reportAssetBucket
    coreImageRepository: coreImageRepository
    coreImageDigest: coreImageDigest
    ownerBootstrapImageDigest: ownerBootstrapImageDigest
    workerImageRepository: workerImageRepository
    workerImageDigest: workerImageDigest
    containerAppsEnvironmentId: containerAppsEnvironmentId
    acrLoginServer: foundation.outputs.acrLoginServer
    acrPullIdentityId: foundation.outputs.acrPullIdentityId
    coreIdentityId: foundation.outputs.coreIdentityId
    workerIdentityId: foundation.outputs.workerIdentityId
    keyVaultUri: foundation.outputs.keyVaultUri
    enableLiveProviders: enableLiveProviders
    enableTranslator: enableTranslator
    enableRankingProvider: enableRankingProvider
    enableTranslationFallback: enableTranslationFallback
    translatorEndpoint: translatorEndpoint
    translatorSourceLanguage: translatorSourceLanguage
    translatorTargetLanguage: translatorTargetLanguage
    translatorVersion: translatorVersion
    translatorMaxCharactersPerRun: translatorMaxCharactersPerRun
    translatorMaxRequestsPerRun: translatorMaxRequestsPerRun
    translatorCostLimitMinorPerRun: translatorCostLimitMinorPerRun
    providerCostLimitMinorPerRun: providerCostLimitMinorPerRun
    providerCostLimitMinorPerDay: providerCostLimitMinorPerDay
    llmMaxCallsPerRun: llmMaxCallsPerRun
    reportMaxAttemptsPerDay: reportMaxAttemptsPerDay
    reportAttemptTimeoutMinutes: reportAttemptTimeoutMinutes
    reportRetryDelayHours: reportRetryDelayHours
    maxRepairCycles: maxRepairCycles
    maxWakeJobs: maxWakeJobs
    workerKedaPollingInterval: workerKedaPollingInterval
    workerReplicaTimeoutSeconds: workerReplicaTimeoutSeconds
    workerCpu: workerCpu
    workerMemory: workerMemory
    coreCpu: coreCpu
    coreMemory: coreMemory
    manualReportDailyQuota: manualReportDailyQuota
  }
}

output resourceGroupId string = resourceGroup.id
output budgetId string = budget.outputs.budgetId
output acrLoginServer string = foundation.outputs.acrLoginServer
output keyVaultUri string = foundation.outputs.keyVaultUri
output containerAppsEnvironmentId string = containerAppsEnvironmentId
output coreIdentityId string = foundation.outputs.coreIdentityId
output workerIdentityId string = foundation.outputs.workerIdentityId
output acrPullIdentityId string = foundation.outputs.acrPullIdentityId
