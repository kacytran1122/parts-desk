// Parts Desk on Azure Container Apps: one small server that stops when nobody uses it, and starts again on the next
// visit. It keeps nothing itself. Inspections and photos are in your Postgres database. See README.md beside this file.

@description('Where it runs. Choose the region of your database, or the closest one.')
param location string = resourceGroup().location

@description('The image, as GitHub names it after a successful check: ghcr.io/kacytran1122/parts-desk@sha256:...')
param image string

@description('What inspectors sign in with. At least 24 random characters.')
@minLength(24)
@secure()
param operatorToken string

@description('The address of your database: postgresql://user:password@host/database')
@minLength(20)
@secure()
param databaseUrl string

@description('Optional, for the size of parts: the width of your printed QR codes in millimetres, such as 35.')
param qrWidthMm string = ''

@description('Leave this out. It names each deployment after its time, so that a changed token is used at once.')
param time string = utcNow('yyyyMMddHHmmss')

var port = 8000
var health = { path: '/healthz', port: port }

resource environment 'Microsoft.App/managedEnvironments@2025-07-01' = {
  name: 'parts-desk'
  location: location
  properties: {
    // Without appLogsConfiguration, Azure stores no logs, which would cost extra. Live ones can always be watched.
    workloadProfiles: [{ name: 'Consumption', workloadProfileType: 'Consumption' }]
  }
}

resource app 'Microsoft.App/containerApps@2025-07-01' = {
  name: 'parts-desk'
  location: location
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: { external: true, targetPort: port, transport: 'http', allowInsecure: false }
      secrets: [
        { name: 'operator-token', value: operatorToken }
        { name: 'database-url', value: databaseUrl }
      ]
    }
    template: {
      revisionSuffix: 'at${time}' // without a new name, a running server would keep the old token
      containers: [
        {
          name: 'parts-desk'
          image: image
          resources: { cpu: 1, memory: '2Gi' }
          env: [
            { name: 'PARTS_DESK_OPS_TOKEN', secretRef: 'operator-token' }
            { name: 'PARTS_DESK_DATABASE_URL', secretRef: 'database-url' }
            { name: 'PARTS_DESK_QR_WIDTH_MM', value: qrWidthMm }
          ]
          probes: [
            // The first two run every second, because the first visitor after a pause waits until the server is ready.
            // It has 50 seconds to start, because the database may have to wake up first.
            { type: 'Startup', httpGet: health, periodSeconds: 1, failureThreshold: 50 }
            { type: 'Readiness', httpGet: health, periodSeconds: 1, timeoutSeconds: 10, failureThreshold: 10 }
            { type: 'Liveness', httpGet: health, periodSeconds: 30, timeoutSeconds: 10, failureThreshold: 3 }
          ]
        }
      ]
      scale: { minReplicas: 0, maxReplicas: 1 } // one, because the limits on sign-ins and photos are in its memory
    }
  }
}

output address string = 'https://${app.properties.configuration.ingress.fqdn}'
