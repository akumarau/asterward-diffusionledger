# Install and run the agent packages

Release: 0.4.0. Target: Python 3.11 or newer.
Verified target: Windows with Python 3.12. Other platforms are not yet verified.

The deterministic runtimes use the Python standard library. Neither package
requires an AI assistant, a model subscription, provider credentials or network access
for its synthetic demonstration.

## Guided Windows demonstration

Use a trusted demo archive. Extract it into a new local folder.
Start PowerShell in that folder and run:

```powershell
.\Start-Demo.ps1
```

The launcher checks the supplied wheel integrity records, creates its own
`.demo-env` and installs only the local wheels. It prints a link to the results.
It never downloads Python, changes execution policy or installs into the
global Python environment.

The optimizer archive demonstrates actual accounting, plan validation and a
synthetic approval/refusal. The ledger archive generates evidence, refuses
an undersized cohort and verifies a declared synthetic review decision.
The combined archive installs both packages and runs the real aggregate handoff.

Checksum records detect changed files. They do not authenticate the publisher.
Only run artifacts and adapter scripts from a source you trust.

If organizational policy blocks PowerShell scripts, follow that policy.
Use the manual installation below; do not bypass execution policy.

## Manual offline installation

From an extracted release folder:

```powershell
python -m venv .demo-env
.\.demo-env\Scripts\python.exe -I -m pip install --disable-pip-version-check --no-index --no-deps .\asterward_relay-0.1.0-py3-none-any.whl
.\.demo-env\Scripts\python.exe -I -m asterward_relay demo --output .\optimizer-demo
```

For Asterward Diffusion Ledger, substitute:

```powershell
.\.demo-env\Scripts\python.exe -I -m pip install --disable-pip-version-check --no-index --no-deps .\diffusionledger-0.4.0-py3-none-any.whl
.\.demo-env\Scripts\python.exe -I -m diffusionledger_core demo --output .\ledger-demo
```

Use a new output directory for each demonstration. Existing demo artifacts
are not silently overwritten. These are illustrative data and review choices,
not measured savings or actual approvals.

Installed console commands are also available under the environment's
`Scripts` folder: `asterward-relay`, `diffusionledger` and
`diffusionledger-verify`.

## Standalone verifier

An auditor does not need to install the package to check an evidence pack.
`diffusionledger-verify-0.4.0.pyz` is one file. It needs Python 3.11 or newer
and nothing else.

```powershell
python -I .\diffusionledger-verify-0.4.0.pyz .\evidence_pack.json
python -I .\diffusionledger-verify-0.4.0.pyz .\evidence_pack.json --usage .\usage.csv --cycle-time .\cycle_time.csv --plan .\plan.json
python -I .\diffusionledger-verify-0.4.0.pyz .\evidence_pack.json --quality .\quality.csv
python -I .\diffusionledger-verify-0.4.0.pyz .\evidence_pack.json --json
```

| Property | Detail |
| --- | --- |
| Checks | Pack schema, evidence digest, attestation digest, run identifier and field rule registry. These are the checks `diffusionledger verify` runs. |
| Original inputs | Optional. Each supplied file is matched to the pack's input manifest by exact SHA-256 and byte size. A mismatch fails the run. `--quality` applies to a pack built with a quality input. Supplying it for any other pack fails the run. |
| Exit codes | 0 when every check passes. 5 when a check fails or the pack cannot be read. 2 for a usage error. |
| Registry | One verifier checks one field rule registry version. It names the pack's version when they differ. |
| Contents | Only the modules verification imports. The model adapter is excluded. `VERIFIER_MANIFEST.json` inside the file lists every module with its SHA-256. |
| Behaviour | Reads files and writes to standard output. No model, process or network use. |

Build it from a checkout with `python tools/build_verifier.py`. It writes
`dist/diffusionledger-verify-0.4.0.pyz` and prints its SHA-256. The build is
byte for byte reproducible from the same source, so two parties can build it
and compare digests. The digest is a checksum record, not a publisher
signature.

The installed `diffusionledger-verify` command runs the same code. See the
[independence and standards note](INDEPENDENCE_AND_STANDARDS.md) for what a
pass does and does not establish.

## Optional host bundle

The optional host archive contains the model neutral agent profile, its own
Python code, resources, tests and build files. Asterward Diffusion Ledger also includes
the synthetic sample inputs and golden output referenced by its instructions.
It can be copied without relying on a personal tools folder.

The host bundle is not a guided demo archive. Use the demo ZIP for the
launcher with supplied wheels, or build a release from the host bundle using
the declared build environment below. The assistant host controls its
available models. No personal host settings are supplied or changed.

## Combined use

Install both wheels into one isolated environment, or use the combined archive.
The explicit command path is:

```powershell
.\.demo-env\Scripts\python.exe -I -m asterward_relay export-demo --output .\combined\handoff
.\.demo-env\Scripts\python.exe -I -m diffusionledger_core analyse-handoff --bundle .\combined\handoff --output .\combined\evidence
.\.demo-env\Scripts\python.exe -I -m diffusionledger_core verify --pack .\combined\evidence\evidence_pack.json
```

The consumer uses the exact validated snapshots. `cost_context.json` remains
outside the authoritative evidence object. No optimizer cost estimate replaces
the financial planning inputs. Schema 2.0 is unchanged.

## Explicit user inputs

The optimizer's new collector boundary is an explicitly supplied `usage.v1`
JSON object, not a live assistant usage database. Its cache semantics are
declared as `disjoint_input`. See [module contracts](MODULES.md).

```powershell
asterward-relay inspect --input .\sanitized-usage.json --pricebook .\declared-prices.json --format markdown --output .\summary.md
asterward-relay review --request .\task.json --output .\review.json
```

An omitted pricebook produces unknown monetary amounts, not zero cost.
The review produces a plan and an approval digest. It does not execute the task.

Existing Asterward Diffusion Ledger inputs and commands remain supported:

```powershell
diffusionledger analyse --usage .\usage.csv --cycle-time .\outcomes.csv --plan .\plan.json --output .\evidence
diffusionledger verify --pack .\evidence\evidence_pack.json
```

Use approved aggregate sources and all existing privacy and evidence rules.
The synthetic bridge does not authorize production aggregation.

## Optional model configuration

No model is selected by default. The portable agent profiles contain no
fixed model requirement. Personal assistant settings are not modified.

An explicit HTTPS chat-completions protocol configuration has this shape:

```json
{
  "kind": "openai_compatible",
  "model": "your-provider-supported-model",
  "endpoint": "https://your-approved-provider.example/chat/completions",
  "api_key_env": "APPROVED_MODEL_API_KEY",
  "timeout_seconds": 45,
  "max_output_tokens": 2048
}
```

The endpoint is a placeholder. Supply an approved endpoint and a model that
actually supports its protocol. Credentials belong in the named environment
variable, not the file. Native tool calling is not required.

```powershell
asterward-relay review --request .\task.json --model-config .\model.json --approve-model-input --output .\review.json
diffusionledger analyse --usage .\usage.csv --cycle-time .\outcomes.csv --plan .\plan.json --output .\evidence --model-config .\model.json --approve-model-input
```

The optimizer sends only the approved task object. The ledger sends only
eligible sentence IDs and their approved renderings. Neither sends audit stores
or raw source CSVs. Models cannot grant permissions or supply review approval.

A `command` adapter configuration uses the same versioned model request
envelope, an explicit model, and a command array invoking a trusted Python
script through the active interpreter. The script reads stdin and returns one
bounded JSON value. No shell is invoked. Its environment is deliberately
minimal; it is trusted code, not a sandbox.

The original ledger `--narrative-command` remains supported with its existing
summary protocol. Do not confuse that legacy summary shape with the generic
adapter envelope.

Transport conformance was checked with fake responses and reference scripts.
No named live provider compatibility, equal model quality or paid run is claimed.
An unavailable provider remains a visible status and the deterministic option
remains available. There is no silent provider switch or retry.

## Unsupported model errors

`400 The requested model is not supported` is a host/provider model selection
failure, not evidence that wheel installation failed.

In your host CLI, use its model selector and, for helper failures, inspect
its subagent view. Choose from that host's currently available options.
Historical model catalogs are not an availability guarantee.

For an explicit package adapter, correct its configured model or protocol.
The deterministic demo needs neither, so it can run while that issue is resolved.

## Build and handover

The source distribution includes code, specifications, tests and build tools.
Build dependencies are declared in `pyproject.toml`: setuptools and wheel.
They are separate from the dependency free deterministic runtime.

On a managed corporate device, use the configured approved team feed or the
CFS proxy for build dependencies. Do not fall back to direct public PyPI.
The release builder itself never restores dependencies or publishes packages.

```powershell
python .\tools\build_release.py
```

An explicitly selected second wheel can also produce the combined archive:

```powershell
python .\tools\build_release.py --other-wheel C:\approved\other-agent.whl
```

Build in an isolated environment with the declared tools installed.
See [module handover](MODULES.md) and [aggregate contract](AGGREGATE_HANDOFF.md).
