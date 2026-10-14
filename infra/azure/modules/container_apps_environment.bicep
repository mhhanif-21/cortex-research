targetScope = 'resourceGroup'

// Membuat ACA Environment baru hanya ketika environment existing tidak dipilih.

@description('Region ACA Environment baru.')
param location string

@description('Tag resource proyek.')
param tags object

@description('Nama ACA Environment baru.')
param environmentName string

@description('ID workspace Log Analytics yang dibuat untuk environment baru.')
param logAnalyticsWorkspaceId string

@description('Customer ID workspace Log Analytics yang dibuat untuk environment baru.')
param logAnalyticsCustomerId string

resource environment 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: environmentName
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logAnalyticsCustomerId
        // API ini menerima ID resource sebagai teks untuk mengambil shared key.
        #disable-next-line use-resource-symbol-reference
        sharedKey: listKeys(logAnalyticsWorkspaceId, '2022-10-01').primarySharedKey
      }
    }
  }
}

output environmentId string = environment.id
