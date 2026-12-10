# Azure DevOps token setup (personal access token)

The Azure DevOps steps use **your own** personal access token (PAT), read from an environment variable. Nothing is
stored in the repo or in workflow files, and the steps never print the token.

## Create a token
1. Azure DevOps > User settings > Personal access tokens > New token.
2. Choose your **organization** (not "All accessible organizations") and a short expiry.
3. Scope, the minimum you need:
   - Reading, reports, release notes: **Work Items (Read)** (`vso.work`).
   - Creating work items (`story-writing`): **Work Items (Read & write)** (`vso.work_write`). Use a separate, short-lived token for this.

## Use it for one terminal session
```powershell
$s = Read-Host "Azure DevOps PAT" -AsSecureString
$env:AZURE_DEVOPS_PAT = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))
```
This keeps it out of your command history and out of files. Do **not** use `setx` or a profile script: they store it permanently.
When you close the terminal it is gone. Revoke the token in Azure DevOps when you no longer need it.

## Things to know
- Treat the token like a password. Anyone who has it can act as you within its scope.
- If a token leaks (chat, ticket, commit), revoke it immediately.
- Microsoft recommends Microsoft Entra tokens or service principals for automation over PATs. These steps use PATs because that was the team's choice.
- Microsoft's documentation gives two different dates for retiring global PATs (December 1, 2026 and January 27, 2027). Use organization-scoped tokens and check
  your organization's PAT policy; a policy may block or limit PAT creation.
- To use a different variable name, set `pat_env` on the step.
