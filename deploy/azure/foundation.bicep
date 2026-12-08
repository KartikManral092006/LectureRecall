param location string = resourceGroup().location
param registryName string
param storageAccountName string
param environmentName string = 'lecturerecall'
param webAppName string = 'lecturerecall'

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: registryName
  location: location
  sku: {
    name: 'Basic'
  }
  properties: {
    adminUserEnabled: true
  }
}

resource storageAccount 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: storageAccountName
  location: location
  sku: {
    name: 'Standard_LRS'
  }
  kind: 'StorageV2'
  properties: {
    minimumTlsVersion: 'TLS1_2'
    allowBlobPublicAccess: false
    supportsHttpsTrafficOnly: true
  }
}

resource fileService 'Microsoft.Storage/storageAccounts/fileServices@2023-05-01' = {
  parent: storageAccount
  name: 'default'
}

resource lectureShare 'Microsoft.Storage/storageAccounts/fileServices/shares@2023-05-01' = {
  parent: fileService
  name: 'lectures'
  properties: {
    shareQuota: 100
  }
}

resource modelShare 'Microsoft.Storage/storageAccounts/fileServices/shares@2023-05-01' = {
  parent: fileService
  name: 'models'
  properties: {
    shareQuota: 10
  }
}

resource environment 'Microsoft.App/managedEnvironments@2026-07-01' = {
  name: environmentName
  location: location
  properties: {
    environmentMode: 'WorkloadProfiles'
    workloadProfiles: [
      {
        name: 'Consumption'
        workloadProfileType: 'Consumption'
      }
    ]
  }
}

resource lectureStorage 'Microsoft.App/managedEnvironments/storages@2026-07-01' = {
  parent: environment
  name: 'lecturevideos'
  properties: {
    azureFile: {
      accountName: storageAccount.name
      accountKey: storageAccount.listKeys().keys[0].value
      shareName: lectureShare.name
      accessMode: 'ReadWrite'
    }
  }
}

resource modelStorage 'Microsoft.App/managedEnvironments/storages@2026-07-01' = {
  parent: environment
  name: 'models'
  properties: {
    azureFile: {
      accountName: storageAccount.name
      accountKey: storageAccount.listKeys().keys[0].value
      shareName: modelShare.name
      accessMode: 'ReadOnly'
    }
  }
}

output registryLoginServer string = registry.properties.loginServer
output webAddress string = 'https://${webAppName}.${environment.properties.defaultDomain}'
output googleRedirectUri string = 'https://${webAppName}.${environment.properties.defaultDomain}/api/auth/callback/google'
