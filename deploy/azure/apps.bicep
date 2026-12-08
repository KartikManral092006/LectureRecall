param location string = resourceGroup().location
param environmentName string = 'lecturerecall'
param webAppName string = 'lecturerecall'
param aiAppName string = 'lecturerecall-ai'
param workerJobName string = 'lecturerecall-worker'
param registryName string
param storageAccountName string
param processingQueueName string = 'lecture-processing'
param queueTokenExpiry string = dateTimeAdd(utcNow('u'), 'P1Y')
param imageTag string

@secure()
param webDatabaseUrl string
@secure()
param aiDatabaseUrl string
@secure()
param internalApiToken string
@secure()
param betterAuthSecret string
param googleClientId string
@secure()
param googleClientSecret string
param privacyContactEmail string = ''
param adminEmails string = ''

param asrModel string = 'small'
param embeddingModel string
param embeddingDimensions int
param rerankerModel string
@secure()
param llmApiKey string = ''
param llmModel string
param llmInputPricePerMtok string
param llmOutputPricePerMtok string
param questionsPerUserPerDay int
param questionsGlobalPerDay int

var aiPort = 8000
var webPort = 3000
var storageRoot = '/app/storage'
var hasLlmKey = !empty(llmApiKey)

resource environment 'Microsoft.App/managedEnvironments@2024-03-01' existing = {
  name: environmentName
}

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: registryName
}

resource storageAccount 'Microsoft.Storage/storageAccounts@2023-05-01' existing = {
  name: storageAccountName
}

resource queueService 'Microsoft.Storage/storageAccounts/queueServices@2023-05-01' = {
  parent: storageAccount
  name: 'default'
}

resource processingQueue 'Microsoft.Storage/storageAccounts/queueServices/queues@2023-05-01' = {
  parent: queueService
  name: processingQueueName
}

var processingMessagesUrl = 'https://${storageAccount.name}.queue.${az.environment().suffixes.storage}/${processingQueue.name}/messages'

var queueAddToken = storageAccount.listAccountSas('2023-05-01', {
  signedServices: 'q'
  signedResourceTypes: 'o'
  signedPermission: 'a'
  signedProtocol: 'https'
  signedExpiry: queueTokenExpiry
}).accountSasToken

var queueClearToken = storageAccount.listAccountSas('2023-05-01', {
  signedServices: 'q'
  signedResourceTypes: 'o'
  signedPermission: 'd'
  signedProtocol: 'https'
  signedExpiry: queueTokenExpiry
}).accountSasToken

var queueConnectionString = 'DefaultEndpointsProtocol=https;AccountName=${storageAccount.name};AccountKey=${storageAccount.listKeys().keys[0].value};EndpointSuffix=${az.environment().suffixes.storage}'

var registryLogin = [
  {
    server: registry.properties.loginServer
    username: registry.listCredentials().username
    passwordSecretRef: 'registry-password'
  }
]

var registrySecret = [
  {
    name: 'registry-password'
    value: registry.listCredentials().passwords[0].value
  }
]

var llmSecret = hasLlmKey
  ? [
      {
        name: 'llm-api-key'
        value: llmApiKey
      }
    ]
  : []

var llmKeyEnvironment = hasLlmKey
  ? [
      {
        name: 'LLM_API_KEY'
        secretRef: 'llm-api-key'
      }
    ]
  : []

resource aiApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: aiAppName
  location: location
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      ingress: {
        external: false
        targetPort: aiPort
        transport: 'http'
        allowInsecure: false
      }
      registries: registryLogin
      secrets: concat(
        registrySecret,
        [
          {
            name: 'database-url'
            value: aiDatabaseUrl
          }
          {
            name: 'internal-api-token'
            value: internalApiToken
          }
        ],
        llmSecret
      )
    }
    template: {
      containers: [
        {
          name: 'ai-api'
          image: '${registry.properties.loginServer}/lecturerecall-ai:${imageTag}'
          command: [
            'uvicorn'
            'ai_service.api:create_app_from_environment'
            '--factory'
            '--host'
            '0.0.0.0'
            '--port'
            string(aiPort)
            '--workers'
            '1'
          ]
          resources: {
            cpu: json('1.25')
            memory: '2.5Gi'
          }
          env: concat(
            [
              {
                name: 'DATABASE_URL'
                secretRef: 'database-url'
              }
              {
                name: 'INTERNAL_API_TOKEN'
                secretRef: 'internal-api-token'
              }
              {
                name: 'STORAGE_ROOT'
                value: storageRoot
              }
              {
                name: 'HF_HOME'
                value: '/app/models/huggingface'
              }
              {
                name: 'HF_HUB_OFFLINE'
                value: '1'
              }
              {
                name: 'HF_HUB_DISABLE_TELEMETRY'
                value: '1'
              }
              {
                name: 'EMBEDDING_MODEL'
                value: embeddingModel
              }
              {
                name: 'EMBEDDING_DIMENSIONS'
                value: string(embeddingDimensions)
              }
              {
                name: 'RERANKER_MODEL'
                value: rerankerModel
              }
              {
                name: 'LLM_MODEL'
                value: llmModel
              }
              {
                name: 'LLM_INPUT_PRICE_PER_MTOK'
                value: llmInputPricePerMtok
              }
              {
                name: 'LLM_OUTPUT_PRICE_PER_MTOK'
                value: llmOutputPricePerMtok
              }
              {
                name: 'QUESTIONS_PER_USER_PER_DAY'
                value: string(questionsPerUserPerDay)
              }
              {
                name: 'QUESTIONS_GLOBAL_PER_DAY'
                value: string(questionsGlobalPerDay)
              }
            ],
            llmKeyEnvironment
          )
          volumeMounts: [
            {
              volumeName: 'models'
              mountPath: '/app/models'
            }
          ]
          probes: [
            {
              type: 'Startup'
              tcpSocket: {
                port: aiPort
              }
              initialDelaySeconds: 10
              periodSeconds: 15
              failureThreshold: 10
              timeoutSeconds: 5
            }
          ]
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 1
      }
      volumes: [
        {
          name: 'models'
          storageType: 'AzureFile'
          storageName: 'models'
        }
      ]
    }
  }
}

resource workerJob 'Microsoft.App/jobs@2024-03-01' = {
  name: workerJobName
  location: location
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Event'
      replicaTimeout: 10800
      replicaRetryLimit: 1
      eventTriggerConfig: {
        parallelism: 1
        replicaCompletionCount: 1
        scale: {
          minExecutions: 0
          maxExecutions: 1
          pollingInterval: 30
          rules: [
            {
              name: 'lecture-processing-queue'
              type: 'azure-queue'
              metadata: {
                accountName: storageAccount.name
                queueName: processingQueue.name
                queueLength: '1'
              }
              auth: [
                {
                  secretRef: 'queue-connection'
                  triggerParameter: 'connection'
                }
              ]
            }
          ]
        }
      }
      registries: registryLogin
      secrets: concat(
        registrySecret,
        [
          {
            name: 'database-url'
            value: aiDatabaseUrl
          }
          {
            name: 'queue-connection'
            value: queueConnectionString
          }
          {
            name: 'processing-queue-url'
            value: '${processingMessagesUrl}?${queueClearToken}'
          }
        ],
        llmSecret
      )
    }
    template: {
      containers: [
        {
          name: 'worker'
          image: '${registry.properties.loginServer}/lecturerecall-ai:${imageTag}'
          command: [
            'python'
            '-m'
            'ai_service.worker'
          ]
          resources: {
            cpu: json('2')
            memory: '4Gi'
          }
          env: concat(
            [
              {
                name: 'DATABASE_URL'
                secretRef: 'database-url'
              }
              {
                name: 'STORAGE_ROOT'
                value: storageRoot
              }
              {
                name: 'WORKER_EXIT_WHEN_IDLE'
                value: 'true'
              }
              {
                name: 'PROCESSING_QUEUE_URL'
                secretRef: 'processing-queue-url'
              }
              {
                name: 'HF_HOME'
                value: '/app/models/huggingface'
              }
              {
                name: 'HF_HUB_OFFLINE'
                value: '1'
              }
              {
                name: 'HF_HUB_DISABLE_TELEMETRY'
                value: '1'
              }
              {
                name: 'ASR_MODEL'
                value: asrModel
              }
              {
                name: 'EMBEDDING_MODEL'
                value: embeddingModel
              }
              {
                name: 'EMBEDDING_DIMENSIONS'
                value: string(embeddingDimensions)
              }
              {
                name: 'LLM_MODEL'
                value: llmModel
              }
              {
                name: 'LLM_INPUT_PRICE_PER_MTOK'
                value: llmInputPricePerMtok
              }
              {
                name: 'LLM_OUTPUT_PRICE_PER_MTOK'
                value: llmOutputPricePerMtok
              }
            ],
            llmKeyEnvironment
          )
          volumeMounts: [
            {
              volumeName: 'lectures'
              mountPath: storageRoot
            }
            {
              volumeName: 'models'
              mountPath: '/app/models'
            }
          ]
        }
      ]
      volumes: [
        {
          name: 'lectures'
          storageType: 'AzureFile'
          storageName: 'lecturevideos'
          mountOptions: 'uid=1000,gid=1000'
        }
        {
          name: 'models'
          storageType: 'AzureFile'
          storageName: 'models'
        }
      ]
    }
  }
}

resource webApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: webAppName
  location: location
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      ingress: {
        external: true
        targetPort: webPort
        transport: 'auto'
        allowInsecure: false
      }
      registries: registryLogin
      secrets: concat(registrySecret, [
        {
          name: 'database-url'
          value: webDatabaseUrl
        }
        {
          name: 'internal-api-token'
          value: internalApiToken
        }
        {
          name: 'better-auth-secret'
          value: betterAuthSecret
        }
        {
          name: 'google-client-secret'
          value: googleClientSecret
        }
        {
          name: 'processing-queue-url'
          value: '${processingMessagesUrl}?${queueAddToken}'
        }
      ])
    }
    template: {
      containers: [
        {
          name: 'web'
          image: '${registry.properties.loginServer}/lecturerecall-web:${imageTag}'
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          env: [
            {
              name: 'DATABASE_URL'
              secretRef: 'database-url'
            }
            {
              name: 'STORAGE_ROOT'
              value: storageRoot
            }
            {
              name: 'AI_API_URL'
              value: 'https://${aiApp.properties.configuration.ingress.fqdn}'
            }
            {
              name: 'INTERNAL_API_TOKEN'
              secretRef: 'internal-api-token'
            }
            {
              name: 'EMBEDDING_DIMENSIONS'
              value: string(embeddingDimensions)
            }
            {
              name: 'BETTER_AUTH_URL'
              value: 'https://${webAppName}.${environment.properties.defaultDomain}'
            }
            {
              name: 'BETTER_AUTH_SECRET'
              secretRef: 'better-auth-secret'
            }
            {
              name: 'GOOGLE_CLIENT_ID'
              value: googleClientId
            }
            {
              name: 'GOOGLE_CLIENT_SECRET'
              secretRef: 'google-client-secret'
            }
            {
              name: 'PRIVACY_CONTACT_EMAIL'
              value: privacyContactEmail
            }
            {
              name: 'ADMIN_EMAILS'
              value: adminEmails
            }
            {
              name: 'PROCESSING_QUEUE_URL'
              secretRef: 'processing-queue-url'
            }
            {
              name: 'HOSTNAME'
              value: '0.0.0.0'
            }
            {
              name: 'PORT'
              value: string(webPort)
            }
          ]
          volumeMounts: [
            {
              volumeName: 'lectures'
              mountPath: storageRoot
            }
          ]
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 1
      }
      volumes: [
        {
          name: 'lectures'
          storageType: 'AzureFile'
          storageName: 'lecturevideos'
          mountOptions: 'uid=1000,gid=1000'
        }
      ]
    }
  }
}

output webAddress string = 'https://${webApp.properties.configuration.ingress.fqdn}'
