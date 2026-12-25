# Security policy

Disyard is a proof of concept. Only the latest release and `main` are supported. A fix lands on `main` and ships in the next release; older releases get no backports.

## Reporting a vulnerability

Report a vulnerability privately, never in a public issue or pull request.
Use GitHub private vulnerability reporting: open the [Security tab](https://github.com/AndoNorth/disyard/security) and choose "Report a vulnerability".

Include what you found, how to reproduce it, and the commit you tested.

## Scorecard branch protection token

The `scorecard` workflow reads classic branch protection through the repository secret `SCORECARD_TOKEN`.
The default `github.token` cannot read it, so without the secret the workflow still runs but the Branch-Protection check scores low.
The workflow falls back to `github.token` when the secret is absent, and `publish_results` works either way.
See the [scorecard-action fine-grained token guide](https://github.com/ossf/scorecard-action/blob/v2.6.0/docs/authentication/fine-grained-auth-token.md) and the `repo_token` row of its [inputs table](https://github.com/ossf/scorecard-action/blob/v2.6.0/README.md#inputs).

To create the secret:

1. Open [New fine-grained personal access token](https://github.com/settings/personal-access-tokens/new).
2. Set the name to `OpenSSF Scorecard Action - AndoNorth/disyard` and the expiration to the maximum of one year.
3. Under Repository access, choose "Only select repositories" and select `AndoNorth/disyard`.
4. Under Repository permissions, set "Administration" to "Read-only". "Metadata: Read-only" is added automatically. Grant nothing else.
5. Generate the token and copy it.
6. In the repository, open Settings, Secrets and variables, Actions, and choose "New repository secret".
7. Set the name to `SCORECARD_TOKEN`, paste the token as the value, and save.
8. Run the `scorecard` workflow from the Actions tab and confirm the Branch-Protection check now reports a score.

The token expires after one year.
Regenerate it before then and update the secret.
