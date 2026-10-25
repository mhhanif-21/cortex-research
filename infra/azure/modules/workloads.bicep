targetScope = 'resourceGroup'

// Workload deployment boundary for the Core Container App and scheduled
// Worker Job. Both workloads resolve named Key Vault secrets through their
// own runtime identities; no secret value is embedded in this template.

@description('Azure region for workload resources.')
param location string

@description('Common project, environment, owner, cost, and expiry tags.')
param tags object

@description('Whether to create the workloads. Foundation-only deployment keeps this false.')
param deployWorkloads bool = false

@description('Core Container App name.')
param coreAppName string

@description('Existing healthy Core revision that retains ingress traffic during a blue-green rollout. Leave empty only for the first deployment.')
param rollbackCoreRevisionName string = ''

@description('Worker Container Apps Job name.')
param workerJobName string

@description('Manual Alembic migration Job name.')
param migrationJobName string

@description('One-time owner profile bootstrap Job name.')
param ownerBootstrapJobName string

@description('Creates the bounded owner bootstrap Job. Keep false except during the F134-T03 production bootstrap.')
param deployOwnerBootstrapJob bool = false

@description('Explicit browser origin allowlist for the Core API.')
param corsAllowedOrigins array

@description('Private Supabase Storage bucket used by report assets.')
param reportAssetBucket string

@description('Core repository name inside the provisioned ACR.')
param coreImageRepository string

@description('Core image SHA-256 digest.')
@minLength(71)
@maxLength(71)
param coreImageDigest string

@description('One-time owner bootstrap image digest.')
@minLength(71)
@maxLength(71)
param ownerBootstrapImageDigest string

@description('Worker repository name inside the provisioned ACR.')
param workerImageRepository string

@description('Worker image SHA-256 digest.')
@minLength(71)
@maxLength(71)
param workerImageDigest string

@description('Container Apps Environment resource ID.')
param containerAppsEnvironmentId string

@description('ACR login server.')
param acrLoginServer string

@description('Dedicated ACR pull identity resource ID.')
param acrPullIdentityId string

@description('Core runtime identity resource ID.')
param coreIdentityId string

@description('Worker runtime identity resource ID.')
param workerIdentityId string

@description('Key Vault URI with the trailing slash.')
param keyVaultUri string

@description('Explicit live provider switch.')
param enableLiveProviders bool = false

@description('Explicit Azure Translator switch.')
param enableTranslator bool = false

@description('Explicit live ranking provider switch. Keep false until the approved adapter and credential boundary exist.')
param enableRankingProvider bool = false

@description('Explicit bounded translation fallback switch. Keep false unless its provider and quota are approved.')
param enableTranslationFallback bool = false

@description('Azure Translator endpoint; the API key is a Key Vault reference.')
param translatorEndpoint string

@description('Azure Translator source language.')
param translatorSourceLanguage string = 'en'

@description('Azure Translator target language.')
param translatorTargetLanguage string = 'id'

@description('Azure Translator cache identity version.')
param translatorVersion string = 'azure-translator-v3'

@description('Per-run Azure Translator character quota.')
param translatorMaxCharactersPerRun int = 20000

@description('Per-run Azure Translator request quota.')
param translatorMaxRequestsPerRun int = 2

@description('Per-run Azure Translator cost cap in application minor units.')
param translatorCostLimitMinorPerRun int = 10

@description('Per-run provider cost cap in application minor units.')
param providerCostLimitMinorPerRun int = 200

@description('Per-day provider cost cap in application minor units.')
param providerCostLimitMinorPerDay int = 600

@description('Maximum LLM calls per report attempt.')
param llmMaxCallsPerRun int = 30

@description('Maximum report attempts per day.')
param reportMaxAttemptsPerDay int = 3

@description('Report attempt timeout in minutes.')
param reportAttemptTimeoutMinutes int = 30

@description('Report retry spacing in hours.')
param reportRetryDelayHours int = 4

@description('Maximum targeted repair cycles.')
param maxRepairCycles int = 3

@description('Maximum jobs claimed per Worker Job invocation.')
param maxWakeJobs int = 5

@description('KEDA polling interval in seconds for the Worker Job event trigger.')
@minValue(10)
@maxValue(120)
param workerKedaPollingInterval int = 15

@description('Worker Job replica timeout in seconds.')
param workerReplicaTimeoutSeconds int = 2100

@description('Worker CPU allocation.')
param workerCpu string = '0.5'

@description('Worker memory allocation.')
param workerMemory string = '1Gi'

@description('Core CPU allocation.')
param coreCpu string = '0.25'

@description('Core memory allocation.')
param coreMemory string = '0.5Gi'

@minValue(1)
@maxValue(100)
@description('Bounded manual Arxiv report submissions allowed per owner per day.')
param manualReportDailyQuota int

// A disabled live-provider gate must fail closed; it must never select a test
// adapter in a production Container Apps Job.
var providerMode = enableLiveProviders ? 'gemini' : 'disabled'
var liveProviderSmokeEnabled = enableLiveProviders ? 'true' : 'false'
var liveGeminiApproved = enableLiveProviders ? 'yes' : 'no'
var geminiDailyRankingEnabled = enableLiveProviders ? 'true' : 'false'
var geminiInactivitySelectionEnabled = enableLiveProviders ? 'true' : 'false'
var translatorEnabled = enableTranslator ? 'true' : 'false'
var rankingProviderEnabled = enableRankingProvider ? 'true' : 'false'
var translationFallbackEnabled = enableTranslationFallback ? 'true' : 'false'
var coreIngressTraffic = empty(rollbackCoreRevisionName) ? [
  {
    latestRevision: true
    weight: 100
  }
] : [
  {
    revisionName: rollbackCoreRevisionName
    weight: 100
  }
]

var coreSecrets = [
  {
    name: 'database-url'
    keyVaultUrl: '${keyVaultUri}secrets/core-database-url'
    identity: coreIdentityId
  }
  {
    name: 'supabase-url'
    keyVaultUrl: '${keyVaultUri}secrets/supabase-url'
    identity: coreIdentityId
  }
  {
    name: 'supabase-service-role-key'
    keyVaultUrl: '${keyVaultUri}secrets/supabase-service-role-key'
    identity: coreIdentityId
  }
  {
    name: 'undo-secret-key'
    keyVaultUrl: '${keyVaultUri}secrets/undo-secret-key'
    identity: coreIdentityId
  }
  {
    // The owner UUID is kept in Key Vault so the one-time bootstrap command
    // can reject an arbitrary target without embedding identity data in Bicep.
    // Container Apps limits internal secret names to 20 characters.  This
    // name is distinct from the Key Vault secret name below.
    name: 'owner-bootstrap-id'
    keyVaultUrl: '${keyVaultUri}secrets/owner-bootstrap-user-id'
    identity: coreIdentityId
  }
]

var workloadSecrets = [
  {
    name: 'database-url'
    keyVaultUrl: '${keyVaultUri}secrets/database-url'
    identity: coreIdentityId
  }
]

var ownerBootstrapSecrets = concat(workloadSecrets, [
  {
    name: 'owner-bootstrap-id'
    keyVaultUrl: '${keyVaultUri}secrets/owner-bootstrap-user-id'
    identity: coreIdentityId
  }
])

var workerSecrets = [
  {
    name: 'database-url'
    keyVaultUrl: '${keyVaultUri}secrets/worker-database-url'
    identity: workerIdentityId
  }
  {
    name: 'keda-database-url'
    keyVaultUrl: '${keyVaultUri}secrets/worker-keda-database-url'
    identity: workerIdentityId
  }
  {
    name: 'gemini-api-key'
    keyVaultUrl: '${keyVaultUri}secrets/gemini-api-key'
    identity: workerIdentityId
  }
  {
    name: 'supabase-url'
    keyVaultUrl: '${keyVaultUri}secrets/supabase-url'
    identity: workerIdentityId
  }
  {
    name: 'supabase-service-role-key'
    keyVaultUrl: '${keyVaultUri}secrets/supabase-service-role-key'
    identity: workerIdentityId
  }
  {
    name: 'gemini-model'
    keyVaultUrl: '${keyVaultUri}secrets/gemini-model'
    identity: workerIdentityId
  }
  {
    name: 'azure-translator-key'
    keyVaultUrl: '${keyVaultUri}secrets/azure-translator-key'
    identity: workerIdentityId
  }
  {
    name: 'azure-translator-region'
    keyVaultUrl: '${keyVaultUri}secrets/azure-translator-region'
    identity: workerIdentityId
  }
]

resource coreApp 'Microsoft.App/containerApps@2024-03-01' = if (deployWorkloads) {
  name: coreAppName
  location: location
  tags: tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${coreIdentityId}': {}
      '${acrPullIdentityId}': {}
    }
  }
  properties: {
    managedEnvironmentId: containerAppsEnvironmentId
    configuration: {
      // Keep the last healthy revision active during an F134 rollout so it
      // remains an immediately usable rollback target until traffic is moved.
      activeRevisionsMode: 'Multiple'
      ingress: {
        external: true
        targetPort: 8000
        transport: 'http'
        allowInsecure: false
        traffic: coreIngressTraffic
      }
      registries: [
        {
          server: acrLoginServer
          identity: acrPullIdentityId
        }
      ]
      secrets: coreSecrets
    }
    template: {
      containers: [
        {
          name: 'core'
          image: '${acrLoginServer}/${coreImageRepository}@${coreImageDigest}'
          resources: {
            cpu: json(coreCpu)
            memory: coreMemory
          }
          env: [
            {
              name: 'CORE_RUNTIME_MODE'
              value: 'production'
            }
            {
              name: 'CORE_ENABLED_CAPABILITIES'
              value: 'papers,triage,settings,library,model-routes,personalization-models,manual-arxiv,custom-search'
            }
            {
              name: 'CORE_REPOSITORY_BINDING'
              value: 'asyncpg-paper-daily,asyncpg-triage-audit,asyncpg-settings-configuration,asyncpg-report-library-notifications,asyncpg-model-routes,asyncpg-personalization-models-private-storage,asyncpg-manual-arxiv,asyncpg-custom-search'
            }
            {
              name: 'CORE_PROVIDER_MODE'
              value: 'arxiv'
            }
            {
              name: 'DATABASE_URL'
              secretRef: 'database-url'
            }
            {
              name: 'SUPABASE_URL'
              secretRef: 'supabase-url'
            }
            {
              name: 'SUPABASE_SERVICE_ROLE_KEY'
              secretRef: 'supabase-service-role-key'
            }
            {
              name: 'SUPABASE_REPORT_ASSET_BUCKET'
              value: reportAssetBucket
            }
            {
              name: 'CORE_CORS_ALLOWED_ORIGINS'
              value: join(corsAllowedOrigins, ',')
            }
            {
              name: 'UNDO_SECRET_KEY'
              secretRef: 'undo-secret-key'
            }
            {
              name: 'OWNER_BOOTSTRAP_USER_ID'
              secretRef: 'owner-bootstrap-id'
            }
            {
              name: 'MANUAL_REPORT_DAILY_QUOTA'
              value: '${manualReportDailyQuota}'
            }
            {
              name: 'REPORT_DAILY_QUOTA'
              value: '${manualReportDailyQuota}'
            }
            {
              name: 'LOG_LEVEL'
              value: 'INFO'
            }
          ]
          probes: [
            {
              type: 'Liveness'
              httpGet: {
                path: '/health'
                port: 8000
              }
              initialDelaySeconds: 10
              periodSeconds: 30
              timeoutSeconds: 3
              failureThreshold: 3
            }
            {
              type: 'Readiness'
              httpGet: {
                path: '/ready'
                port: 8000
              }
              initialDelaySeconds: 10
              periodSeconds: 30
              timeoutSeconds: 5
              failureThreshold: 3
            }
          ]
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 1
      }
    }
  }
}

resource workerJob 'Microsoft.App/jobs@2024-03-01' = if (deployWorkloads) {
  name: workerJobName
  location: location
  tags: tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${workerIdentityId}': {}
      '${acrPullIdentityId}': {}
    }
  }
  properties: {
    environmentId: containerAppsEnvironmentId
    configuration: {
      triggerType: 'Event'
      replicaTimeout: workerReplicaTimeoutSeconds
      replicaRetryLimit: 0
      eventTriggerConfig: {
        parallelism: 1
        replicaCompletionCount: 1
        scale: {
          pollingInterval: workerKedaPollingInterval
          minExecutions: 0
          // One execution can already claim `maxWakeJobs` rows. Keeping this
          // at one caps the concurrent asyncpg pools below the Supabase
          // session-mode connection limit.
          maxExecutions: 1
          rules: [
            {
              name: 'job-queue-depth'
              type: 'postgresql'
              metadata: {
                connectionFromEnv: 'KEDA_DATABASE_URL'
                query: 'SELECT COALESCE(COUNT(*), 0) FROM cortex.job_queue WHERE status IN (\'queued\', \'retryable\') AND (next_attempt_at IS NULL OR next_attempt_at <= NOW())'
                targetQueryValue: '1'
              }
            }
          ]
        }
      }
      registries: [
        {
          server: acrLoginServer
          identity: acrPullIdentityId
        }
      ]
      secrets: workerSecrets
    }
    template: {
      containers: [
        {
          name: 'worker'
          image: '${acrLoginServer}/${workerImageRepository}@${workerImageDigest}'
          resources: {
            cpu: json(workerCpu)
            memory: workerMemory
          }
          env: [
            {
              name: 'WORKER_RUNTIME_MODE'
              value: 'production'
            }
            {
              name: 'WORKER_ENABLED_CAPABILITIES'
              value: 'daily-discovery,inactivity-autonomous-generation,personalization-inference,report-v2-private-assets'
            }
            {
              name: 'WORKER_REPOSITORY_BINDING'
              value: 'asyncpg-job-queue-daily-discovery,asyncpg-personalization-inference,asyncpg-v2-report-private-assets'
            }
            {
              name: 'DATABASE_URL'
              secretRef: 'database-url'
            }
            {
              name: 'KEDA_DATABASE_URL'
              secretRef: 'keda-database-url'
            }
            {
              name: 'SUPABASE_URL'
              secretRef: 'supabase-url'
            }
            {
              name: 'SUPABASE_SERVICE_ROLE_KEY'
              secretRef: 'supabase-service-role-key'
            }
            {
              name: 'SUPABASE_REPORT_ASSET_BUCKET'
              value: reportAssetBucket
            }
            {
              name: 'WORKER_ID'
              value: workerJobName
            }
            {
              name: 'MAX_WAKE_JOBS'
              value: '${maxWakeJobs}'
            }
            {
              name: 'WORKER_INVOCATION_TIMEOUT_SECONDS'
              value: '${workerReplicaTimeoutSeconds}'
            }
            {
              name: 'REPORT_DAILY_QUOTA'
              value: '${manualReportDailyQuota}'
            }
            {
              name: 'PROVIDER_MODE'
              value: providerMode
            }
            {
              name: 'LIVE_PROVIDER_SMOKE_ENABLED'
              value: liveProviderSmokeEnabled
            }
            {
              name: 'TERMINAL_LIVE_GEMINI_APPROVED'
              value: liveGeminiApproved
            }
            {
              name: 'GEMINI_DAILY_RANKING_ENABLED'
              value: geminiDailyRankingEnabled
            }
            {
              name: 'GEMINI_INACTIVITY_SELECTION_ENABLED'
              value: geminiInactivitySelectionEnabled
            }
            {
              name: 'LLM_GENERATION_ENABLED'
              value: enableLiveProviders ? 'true' : 'false'
            }
            {
              name: 'RANKING_PROVIDER_ENABLED'
              value: rankingProviderEnabled
            }
            {
              name: 'TRANSLATION_FALLBACK_ENABLED'
              value: translationFallbackEnabled
            }
            {
              name: 'TRAINING_ENABLED'
              value: 'false'
            }
            {
              name: 'SUMMARY_ENABLED'
              value: 'false'
            }
            {
              name: 'GEMINI_API_KEY'
              secretRef: 'gemini-api-key'
            }
            {
              name: 'GEMINI_MODEL'
              secretRef: 'gemini-model'
            }
            {
              name: 'AZURE_TRANSLATOR_ENABLED'
              value: translatorEnabled
            }
            {
              name: 'AZURE_TRANSLATOR_AUTH_MODE'
              value: 'local_api_key'
            }
            {
              name: 'AZURE_TRANSLATOR_ENDPOINT'
              value: translatorEndpoint
            }
            {
              name: 'AZURE_TRANSLATOR_API_KEY'
              secretRef: 'azure-translator-key'
            }
            {
              name: 'AZURE_TRANSLATOR_REGION'
              secretRef: 'azure-translator-region'
            }
            {
              name: 'AZURE_TRANSLATOR_SOURCE_LANGUAGE'
              value: translatorSourceLanguage
            }
            {
              name: 'AZURE_TRANSLATOR_TARGET_LANGUAGE'
              value: translatorTargetLanguage
            }
            {
              name: 'AZURE_TRANSLATOR_VERSION'
              value: translatorVersion
            }
            {
              name: 'AZURE_TRANSLATOR_MAX_CHARACTERS_PER_RUN'
              value: '${translatorMaxCharactersPerRun}'
            }
            {
              name: 'AZURE_TRANSLATOR_MAX_REQUESTS_PER_RUN'
              value: '${translatorMaxRequestsPerRun}'
            }
            {
              name: 'AZURE_TRANSLATOR_TIMEOUT_SECONDS'
              value: '15'
            }
            {
              name: 'AZURE_TRANSLATOR_MAX_RETRIES'
              value: '1'
            }
            {
              name: 'AZURE_TRANSLATOR_CACHE_ENABLED'
              value: 'true'
            }
            {
              name: 'AZURE_TRANSLATOR_COST_LIMIT_MINOR_PER_RUN'
              value: '${translatorCostLimitMinorPerRun}'
            }
            {
              name: 'PROVIDER_QUOTA_FAIL_CLOSED'
              value: 'true'
            }
            {
              name: 'LLM_MAX_CALLS_PER_RUN'
              value: '${llmMaxCallsPerRun}'
            }
            {
              name: 'REPORT_MAX_ATTEMPTS_PER_DAY'
              value: '${reportMaxAttemptsPerDay}'
            }
            {
              name: 'REPORT_ATTEMPT_TIMEOUT_MINUTES'
              value: '${reportAttemptTimeoutMinutes}'
            }
            {
              name: 'REPORT_RETRY_DELAY_HOURS'
              value: '${reportRetryDelayHours}'
            }
            {
              name: 'MAX_REPAIR_CYCLES'
              value: '${maxRepairCycles}'
            }
            {
              name: 'PROVIDER_COST_LIMIT_MINOR_PER_RUN'
              value: '${providerCostLimitMinorPerRun}'
            }
            {
              name: 'PROVIDER_COST_LIMIT_MINOR_PER_DAY'
              value: '${providerCostLimitMinorPerDay}'
            }
            {
              name: 'LOG_LEVEL'
              value: 'INFO'
            }
          ]
        }
      ]
    }
  }
}

// Job migrasi manual memakai image Core dan hanya mengakses secret database.
resource migrationJob 'Microsoft.App/jobs@2024-03-01' = if (deployWorkloads) {
  name: migrationJobName
  location: location
  tags: tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${coreIdentityId}': {}
      '${acrPullIdentityId}': {}
    }
  }
  properties: {
    environmentId: containerAppsEnvironmentId
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 1800
      replicaRetryLimit: 0
      manualTriggerConfig: {
        parallelism: 1
        replicaCompletionCount: 1
      }
      registries: [
        {
          server: acrLoginServer
          identity: acrPullIdentityId
        }
      ]
      secrets: workloadSecrets
    }
    template: {
      containers: [
        {
          name: 'database-migration'
          image: '${acrLoginServer}/${coreImageRepository}@${coreImageDigest}'
          command: ['alembic']
          args: ['upgrade', 'head']
          resources: {
            cpu: json(coreCpu)
            memory: coreMemory
          }
          env: [
            {
              name: 'DATABASE_URL'
              secretRef: 'database-url'
            }
          ]
        }
      ]
    }
  }
}

// Bootstrap tetap memiliki job, secret, dan sakelar independen dari migrasi.
// Job ini memakai identitas pemilik hanya ketika bootstrap diminta eksplisit.
resource ownerBootstrapJob 'Microsoft.App/jobs@2024-03-01' = if (deployOwnerBootstrapJob) {
  name: ownerBootstrapJobName
  location: location
  tags: tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${coreIdentityId}': {}
      '${acrPullIdentityId}': {}
    }
  }
  properties: {
    environmentId: containerAppsEnvironmentId
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 300
      replicaRetryLimit: 0
      manualTriggerConfig: {
        parallelism: 1
        replicaCompletionCount: 1
      }
      registries: [
        {
          server: acrLoginServer
          identity: acrPullIdentityId
        }
      ]
      secrets: ownerBootstrapSecrets
    }
    template: {
      containers: [
        {
          name: 'owner-bootstrap'
          image: '${acrLoginServer}/${coreImageRepository}@${ownerBootstrapImageDigest}'
          command: [
            'sh'
          ]
          args: [
            '-lc'
            'python -m core_service.infrastructure.profile_bootstrap --user-id "$OWNER_BOOTSTRAP_USER_ID"'
          ]
          resources: {
            cpu: json(coreCpu)
            memory: coreMemory
          }
          env: [
            {
              name: 'DATABASE_URL'
              secretRef: 'database-url'
            }
            {
              name: 'OWNER_BOOTSTRAP_USER_ID'
              secretRef: 'owner-bootstrap-id'
            }
          ]
        }
      ]
    }
  }
}

output coreAppId string = deployWorkloads ? coreApp.id : ''
output workerJobId string = deployWorkloads ? workerJob.id : ''
output migrationJobId string = deployWorkloads ? migrationJob.id : ''
