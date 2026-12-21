// CredVoice on Azure: one Container App (API + web app), PostgreSQL Flexible Server
// and Log Analytics. Deploy into an empty resource group:
//   az deployment group create -g <group> -f infra/main.bicep -p infra/main.bicepparam
targetScope = 'resourceGroup'

@description('Azure region for every resource.')
param location string = resourceGroup().location

@description('Short prefix for resource names (lowercase letters and digits).')
@minLength(3)
@maxLength(12)
param prefix string = 'credvoice'

@description('Container image to run, e.g. ghcr.io/<owner>/provider-credentialing-voice-agent:1.0.0')
param image string

@description('Registry login for a private image. Leave empty for a public image.')
param registryServer string = 'ghcr.io'
param registryUsername string = ''
@secure()
param registryPassword string = ''

@description('Administrator login for PostgreSQL.')
param postgresAdminLogin string = 'credvoice'
@secure()
@minLength(16)
param postgresAdminPassword string

@description('PostgreSQL compute tier. Burstable suits a pilot; use GeneralPurpose for production load.')
@allowed(['Burstable', 'GeneralPurpose'])
param postgresTier string = 'Burstable'
param postgresSku string = 'Standard_B2s'
param postgresStorageGb int = 64
@description('Zone-redundant standby for PostgreSQL (GeneralPurpose only).')
param postgresHighAvailability bool = false

@description('At least 32 random characters. Signs sessions and call tokens.')
@secure()
@minLength(32)
param secretKey string
@description('Fernet key that encrypts licence numbers, DEA numbers and tax IDs.')
@secure()
param encryptionKey string

@description('"rules" runs offline; "anthropic" lets Claude run the calls and read results.')
@allowed(['rules', 'anthropic'])
param llmProvider string = 'anthropic'
@secure()
param anthropicApiKey string = ''
param claudeModel string = 'claude-opus-5-5'

@description('"simulated" uses the payer simulator; "twilio" places real phone calls.')
@allowed(['simulated', 'twilio'])
param voiceChannel string = 'simulated'
param twilioAccountSid string = ''
@secure()
param twilioAuthToken string = ''
param twilioFromNumber string = ''

@description('"live" checks NPPES and the OIG exclusion list; "fixtures" uses bundled sample data.')
@allowed(['live', 'fixtures'])
param verificationMode string = 'live'

@description('Public https address users and Twilio reach. Empty uses the Container Apps address.')
param publicBaseUrl string = ''

@description('Load the demo organization on start (sales and trial environments only).')
param seedDemo bool = false

param minReplicas int = 1
param maxReplicas int = 3

var appName = '${prefix}-app'
var databaseName = 'credvoice'
var usesRegistryLogin = !empty(registryUsername)
var tags = { app: 'credvoice' }

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${prefix}-logs'
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 90
  }
}

resource environment 'Microsoft.App/managedEnvironments@2025-01-01' = {
  name: '${prefix}-env'
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
  }
}

resource postgres 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: '${prefix}-pg-${uniqueString(resourceGroup().id)}'
  location: location
  tags: tags
  sku: {
    name: postgresSku
    tier: postgresTier
  }
  properties: {
    version: '17'
    administratorLogin: postgresAdminLogin
    administratorLoginPassword: postgresAdminPassword
    storage: {
      storageSizeGB: postgresStorageGb
      autoGrow: 'Enabled'
    }
    backup: {
      backupRetentionDays: 35
      geoRedundantBackup: 'Disabled'
    }
    highAvailability: {
      mode: postgresHighAvailability ? 'ZoneRedundant' : 'Disabled'
    }
    authConfig: {
      activeDirectoryAuth: 'Disabled'
      passwordAuth: 'Enabled'
    }
  }
}

resource database 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = {
  parent: postgres
  name: databaseName
  properties: {
    charset: 'UTF8'
    collation: 'en_US.utf8'
  }
}

// Lets Azure services (the Container Apps environment) reach the server. For a
// private network, put the environment and the server in a VNet instead (see RUNBOOK).
resource allowAzure 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2024-08-01' = {
  parent: postgres
  name: 'AllowAzureServices'
  properties: {
    startIpAddress: '0.0.0.0'
    endIpAddress: '0.0.0.0'
  }
}

var defaultUrl = 'https://${appName}.${environment.properties.defaultDomain}'
var baseUrl = empty(publicBaseUrl) ? defaultUrl : publicBaseUrl
var databaseUrl = 'postgresql+psycopg://${postgresAdminLogin}:${uriComponent(postgresAdminPassword)}@${postgres.properties.fullyQualifiedDomainName}:5432/${databaseName}?sslmode=require'

var baseSecrets = [
  { name: 'database-url', value: databaseUrl }
  { name: 'secret-key', value: secretKey }
  { name: 'encryption-key', value: encryptionKey }
]
var optionalSecrets = concat(
  empty(anthropicApiKey) ? [] : [{ name: 'anthropic-api-key', value: anthropicApiKey }],
  empty(twilioAuthToken) ? [] : [{ name: 'twilio-auth-token', value: twilioAuthToken }],
  usesRegistryLogin ? [{ name: 'registry-password', value: registryPassword }] : []
)

var baseEnv = [
  { name: 'CREDVOICE_ENV', value: 'production' }
  { name: 'CREDVOICE_DATABASE_URL', secretRef: 'database-url' }
  { name: 'CREDVOICE_SECRET_KEY', secretRef: 'secret-key' }
  { name: 'CREDVOICE_ENCRYPTION_KEY', secretRef: 'encryption-key' }
  { name: 'CREDVOICE_PUBLIC_BASE_URL', value: baseUrl }
  { name: 'CREDVOICE_CORS_ORIGINS', value: '["${baseUrl}"]' }
  { name: 'CREDVOICE_LLM_PROVIDER', value: llmProvider }
  { name: 'CREDVOICE_CLAUDE_MODEL', value: claudeModel }
  { name: 'CREDVOICE_CLAUDE_DIALOGUE_MODEL', value: claudeModel }
  { name: 'CREDVOICE_VOICE_CHANNEL', value: voiceChannel }
  { name: 'CREDVOICE_VERIFICATION_MODE', value: verificationMode }
  { name: 'CREDVOICE_SCHEDULER_ENABLED', value: 'true' }
  { name: 'CREDVOICE_SEED_DEMO', value: string(seedDemo) }
  { name: 'FORWARDED_ALLOW_IPS', value: '*' }
]
var optionalEnv = concat(
  empty(anthropicApiKey) ? [] : [{ name: 'CREDVOICE_ANTHROPIC_API_KEY', secretRef: 'anthropic-api-key' }],
  voiceChannel == 'twilio'
    ? [
        { name: 'CREDVOICE_TWILIO_ACCOUNT_SID', value: twilioAccountSid }
        { name: 'CREDVOICE_TWILIO_FROM_NUMBER', value: twilioFromNumber }
        { name: 'CREDVOICE_TWILIO_AUTH_TOKEN', secretRef: 'twilio-auth-token' }
      ]
    : []
)

resource app 'Microsoft.App/containerApps@2025-01-01' = {
  name: appName
  location: location
  tags: tags
  dependsOn: [database, allowAzure]
  properties: {
    managedEnvironmentId: environment.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8000
        transport: 'auto' // HTTP/1.1 upgrade keeps the Twilio WebSocket working
        allowInsecure: false
      }
      secrets: concat(baseSecrets, optionalSecrets)
      registries: usesRegistryLogin
        ? [{ server: registryServer, username: registryUsername, passwordSecretRef: 'registry-password' }]
        : []
    }
    template: {
      containers: [
        {
          name: 'credvoice'
          image: image
          resources: {
            cpu: json('1.0')
            memory: '2Gi'
          }
          env: concat(baseEnv, optionalEnv)
          probes: [
            {
              type: 'Startup'
              httpGet: { path: '/healthz', port: 8000 }
              periodSeconds: 5
              failureThreshold: 36 // migrations run before the server starts
            }
            {
              type: 'Liveness'
              httpGet: { path: '/healthz', port: 8000 }
              periodSeconds: 30
            }
            {
              type: 'Readiness'
              httpGet: { path: '/readyz', port: 8000 }
              periodSeconds: 10
            }
          ]
        }
      ]
      scale: {
        minReplicas: minReplicas
        maxReplicas: maxReplicas
        rules: [
          {
            name: 'http'
            http: { metadata: { concurrentRequests: '50' } }
          }
        ]
      }
    }
  }
}

output url string = baseUrl
output twilioStatusCallbackBase string = '${baseUrl}/api/voice/twilio/status'
output postgresHost string = postgres.properties.fullyQualifiedDomainName
