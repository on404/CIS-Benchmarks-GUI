# Make a release of the app

1. Put the new number in `cisgui/__init__.py` and in `CHANGELOG.md`, and commit it.
2. Push a tag with the same number:

   ```bash
   git tag v1.0.0
   git push origin v1.0.0
   ```

`.github/workflows/release.yml` tests and builds the app on Windows, macOS and Linux, adds `SHA256SUMS` and a proof of where it was built, and makes a **draft** release. Look at the draft on the Releases page, then publish it.

This works without certificates. The apps are not signed then, so Windows SmartScreen and macOS Gatekeeper warn before they open them. The steps that sign run by themselves once the secrets below exist (Settings, Secrets and variables, Actions).

## Windows: Azure Artifact Signing

Needs a paid Azure account with an Artifact Signing account and a certificate profile, after Microsoft checked who you are. Microsoft accepts only some countries, so look at that first.

| Name | Kind | What it is |
| --- | --- | --- |
| `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET` | secrets | An app registration with the role to sign with the certificate profile |
| `AZURE_SIGNING_ENDPOINT` | variable | The address for the region of the account |
| `AZURE_SIGNING_ACCOUNT`, `AZURE_SIGNING_PROFILE` | variables | The names of the account and the profile |

## macOS: Developer ID

Needs a membership of the Apple Developer Program.

| Name | Kind | What it is |
| --- | --- | --- |
| `APPLE_CERTIFICATE` | secret | The "Developer ID Application" certificate with its key as a `.p12` file, in base64: `base64 -i sign.p12` |
| `APPLE_CERTIFICATE_PASSWORD` | secret | The password of that file |
| `APPLE_ID`, `APPLE_TEAM_ID` | secrets | The account and the team that send the app to Apple to be checked |
| `APPLE_APP_PASSWORD` | secret | An app-specific password of that account, not its normal password |
