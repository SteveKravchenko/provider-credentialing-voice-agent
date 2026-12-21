// Values come from environment variables so no secret is stored in the repository.
// See docs/RUNBOOK.md for how to generate each one.
using 'main.bicep'

param prefix = readEnvironmentVariable('CREDVOICE_PREFIX', 'credvoice')
param image = readEnvironmentVariable('CREDVOICE_IMAGE')
param registryUsername = readEnvironmentVariable('CREDVOICE_REGISTRY_USERNAME', '')
param registryPassword = readEnvironmentVariable('CREDVOICE_REGISTRY_PASSWORD', '')
param postgresAdminPassword = readEnvironmentVariable('CREDVOICE_POSTGRES_PASSWORD')
param secretKey = readEnvironmentVariable('CREDVOICE_SECRET_KEY')
param encryptionKey = readEnvironmentVariable('CREDVOICE_ENCRYPTION_KEY')
param llmProvider = readEnvironmentVariable('CREDVOICE_LLM_PROVIDER', 'anthropic')
param anthropicApiKey = readEnvironmentVariable('ANTHROPIC_API_KEY', '')
param voiceChannel = readEnvironmentVariable('CREDVOICE_VOICE_CHANNEL', 'simulated')
param twilioAccountSid = readEnvironmentVariable('CREDVOICE_TWILIO_ACCOUNT_SID', '')
param twilioAuthToken = readEnvironmentVariable('CREDVOICE_TWILIO_AUTH_TOKEN', '')
param twilioFromNumber = readEnvironmentVariable('CREDVOICE_TWILIO_FROM_NUMBER', '')
param publicBaseUrl = readEnvironmentVariable('CREDVOICE_PUBLIC_BASE_URL', '')
param seedDemo = bool(readEnvironmentVariable('CREDVOICE_SEED_DEMO', 'false'))
