# Azure DevOps step template

[`aas-test-engine.yml`](aas-test-engine.yml) checks a running AAS server with this engine and
publishes one JSON and one HTML report per profile as a pipeline artifact.

## Include the template

Either reference this repository (needs a GitHub service connection in the Azure DevOps project):

```yaml
resources:
  repositories:
    - repository: aasTestEngine
      type: github
      endpoint: <github-service-connection>
      name: Alaettin/aas-test-engine
      ref: refs/tags/v1.1.0

steps:
  - template: ci/azure-pipelines/aas-test-engine.yml@aasTestEngine
    parameters:
      baseUrl: $(AAS_BASE_URL)
      aasId: $(AAS_ID)
      submodelId: $(SUBMODEL_ID)
      assetId: $(ASSET_ID)
```

or copy `aas-test-engine.yml` into your repository and reference it by path
(`- template: <path>/aas-test-engine.yml`). The engine itself is installed with pip from GitHub
in both cases, pinned by `engineRef`.

The step needs a server that is already running and reachable from the agent, e.g. a deployment
stage that runs after the deployment, or a service started earlier in the same job.

## Parameters

| Name | Default | Meaning |
| :--- | :--- | :--- |
| `baseUrl` | (required) | Base URL of the server under test |
| `profiles` | AAS Repository, Submodel Repository, Discovery (all SSP-002) | Profiles to check; a unique part of the identifier is enough |
| `aasId` | empty | AAS to test with instead of the first entry of `GET /shells` |
| `submodelId` | empty | Submodel to test with instead of looking it up |
| `assetId` | empty | `globalAssetId` of that AAS, required by the discovery profile |
| `apiVersion` | `3.1` | AAS API version |
| `engineRef` | `v1.1.0` | Git tag of the engine |
| `engineRepository` | this repository | Where to install the engine from |
| `extraArgs` | empty | Further `check_server` arguments, e.g. `--filter 'GetAll*'` or `--header 'Authorization: Bearer $(TOKEN)'` |
| `gate` | `false` | `false`: a failing profile marks the step "succeeded with issues"; `true`: it fails the pipeline |
| `pythonVersion` | `3.11` | Python on the agent |
| `artifactName` | `aas-test-engine` | Name of the published artifact |

Servers without the list endpoints `GET /shells` and `GET /submodels` should set `aasId`,
`submodelId` and `assetId`. The suites that test the lists themselves (`GetAll*`) still run
and report the missing endpoints; exclude them with `extraArgs: --filter '*~GetAll*'` if that
is intended.

## Report first, gate later

Start with `gate: false` and look at the reports. Once a profile is green, check it in a
separate template call with `gate: true`, so it cannot regress:

```yaml
  - template: ci/azure-pipelines/aas-test-engine.yml@aasTestEngine
    parameters:
      baseUrl: $(AAS_BASE_URL)
      profiles: [SubmodelRepositoryServiceSpecification/SSP-002]
      submodelId: $(SUBMODEL_ID)
      gate: true
      artifactName: aas-test-engine-gate
```
