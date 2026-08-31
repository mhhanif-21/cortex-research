// Copy to a local .bicepparam file and replace only non-secret values.
// Do not commit the copied file if it contains owner-specific deployment data.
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

// Keep false for validation environments. Production local parameters should
// enable purge protection after the owner accepts the retention trade-off.
param keyVaultPurgeProtection = false

// Foundation only: create Azure resource and identity boundaries first.
param deployWorkloads = false
// The deployment entrypoint requires an explicit bounded policy even though
// this foundation example does not create the Core or Worker workloads.
param manualReportDailyQuota = 1
