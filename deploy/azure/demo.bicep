// The public demo of Parts Desk on Azure Container Apps. Everybody may try it without signing in: the server reads a
// photo, answers and forgets it, and inspections stay in the browser of each visitor. So it needs no database and no
// password. It stops when nobody uses it, and starts again on the next visit. The full app is in main.bicep.

@description('Where it runs. Some accounts, such as those of students, may only use a few regions: see README.md.')
param location string = resourceGroup().location

@description('The image, as GitHub names it after a successful check: ghcr.io/kacytran1122/parts-desk@sha256:...')
param image string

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

resource demo 'Microsoft.App/containerApps@2025-07-01' = {
  name: 'parts-desk-demo'
  location: location
  properties: {
    environmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: { external: true, targetPort: port, transport: 'http', allowInsecure: false }
    }
    template: {
      containers: [
        {
          name: 'parts-desk-demo'
          image: image
          resources: { cpu: 1, memory: '2Gi' }
          env: [{ name: 'PARTS_DESK_PUBLIC_DEMO', value: '1' }]
          probes: [
            // The first two run every second, because the first visitor after a pause waits until the server is ready.
            { type: 'Startup', httpGet: health, periodSeconds: 1, failureThreshold: 50 }
            { type: 'Readiness', httpGet: health, periodSeconds: 1, timeoutSeconds: 10, failureThreshold: 10 }
            { type: 'Liveness', httpGet: health, periodSeconds: 30, timeoutSeconds: 10, failureThreshold: 3 }
          ]
        }
      ]
      scale: { minReplicas: 0, maxReplicas: 1 } // never more than one, so that many visitors cannot make it expensive
    }
  }
}

output address string = 'https://${demo.properties.configuration.ingress.fqdn}'
