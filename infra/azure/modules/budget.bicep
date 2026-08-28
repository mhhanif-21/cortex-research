targetScope = 'resourceGroup'

// Resource-group budget boundary for Azure Cost Management. The budget emits
// owner alerts; it is intentionally not represented as an automatic billing
// kill switch. Runtime/provider fail-closed controls remain separate.

@description('Budget name within the resource group scope.')
param budgetName string

@description('Monthly budget amount in the subscription billing currency.')
param budgetAmount int

@description('Budget period start in ISO-8601 format.')
param budgetStartDate string

@description('Budget period end in ISO-8601 format.')
param budgetEndDate string

@description('Owner email addresses receiving threshold alerts.')
param budgetContactEmails array

resource budget 'Microsoft.Consumption/budgets@2023-11-01' = {
  name: budgetName
  properties: {
    category: 'Cost'
    amount: budgetAmount
    timeGrain: 'Monthly'
    timePeriod: {
      startDate: budgetStartDate
      endDate: budgetEndDate
    }
    notifications: {
      actual25: {
        enabled: true
        operator: 'GreaterThanOrEqualTo'
        threshold: 25
        thresholdType: 'Actual'
        contactEmails: budgetContactEmails
        locale: 'en-us'
      }
      actual50: {
        enabled: true
        operator: 'GreaterThanOrEqualTo'
        threshold: 50
        thresholdType: 'Actual'
        contactEmails: budgetContactEmails
        locale: 'en-us'
      }
      actual75: {
        enabled: true
        operator: 'GreaterThanOrEqualTo'
        threshold: 75
        thresholdType: 'Actual'
        contactEmails: budgetContactEmails
        locale: 'en-us'
      }
      actual100: {
        enabled: true
        operator: 'GreaterThanOrEqualTo'
        threshold: 100
        thresholdType: 'Actual'
        contactEmails: budgetContactEmails
        locale: 'en-us'
      }
    }
  }
}

output budgetId string = budget.id
