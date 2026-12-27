# Rusty-Mill GitHub App registration walkthrough

**Planning only.** This PR authorizes no registration, installation, credential
operation or deployment. Use the following steps only in a separately approved
window. Stop after each authorized phase. Keep observation running and admission
disabled. Do not edit the existing pilot or dispatcher.

## 1. Confirm the worksheet with the owner

The proposed first target is rusty_mill. Confirm that selection and recheck
the protected registry before registration. Use two separate private Apps
owned by Rusty-Mill (308844696). Neither App needs organization or user
permissions. Leave all unlisted permissions at no access.

| Field | Reader | Target |
| --- | --- | --- |
| Proposed globally unique name | RM Hive Host Reader | RM Hive Canary Rusty Mill |
| Description | Inspect protected queue controls | Inspect evidence and support a future queue canary |
| Homepage | https://github.com/Rusty-Mill/.github | https://github.com/Rusty-Mill/.github |
| Only selected repository | .github (1311273707) | rusty_mill (1347460591) |
| Repository read | Contents, Variables | Actions, Checks, Contents, Pull requests |
| Repository read and write | None | Merge queues only |
| Automatic metadata | Read | Read |

Selected installation scope does not suppress baseline public repository
read access. Independently verify the selected installation list and later
the exact one-repository token scope. Keep rusty-remind-me unselected.
No ruleset bypass or permission escalation. Stop on any discrepancy.

## 2. Register the reader first, then the target

1. Sign in as an authorized organization administrator. From the organization
   settings open Developer settings → GitHub Apps → New GitHub App. Verify
   the owner is Rusty-Mill before entering anything.
2. Copy the corresponding name, description and homepage from the table.
   If the name is taken, obtain a confirmed alternative. Leave callback and
   setup URLs blank. Leave OAuth during installation and device flow off.
3. Disable the webhook Active option. Leave webhook fields empty and subscribe
   to no events. Do not create a client secret.
4. Expand repository permissions and apply only the table. Select **Only on
   this account**. Have an independent reviewer compare every field before
   selecting **Create GitHub App**. If the UI or available permissions differ,
   stop. Do not generate a private key or configure a signing identity.
5. Record the actual owner, numeric App ID, public client ID, slug and saved
   permission summary. Never guess the slug. Repeat for the other role only
   when its registration is authorized. Verify the identities are distinct.

## 3. Install only under separate authorization

1. Open each App's settings and choose Install App. Select Rusty-Mill and
   **Only select repositories**. Choose the single repository in its column.
2. Verify the organization, repository and permissions again before Install.
   If asked for broader access or a credential, stop and report the prompt.
3. Inspect Installed GitHub Apps → Configure. Record installation ID,
   full selected list, active status, effective permission summary and any
   pending changes. Require independent confirmation before continuing.
4. Reject pilot App 5980572 / installation 187201990 and dispatcher App
   6312250 / installation 195236441 for either role. Never adjust their
   configuration as part of this procedure.

## 4. Stop and return public evidence

| Evidence | Reader | Target |
| --- | --- | --- |
| Owner, App ID, client ID, slug | pending | pending |
| Installation ID and selected repository ID | pending | pending |
| Permission review, UTC and reviewer | pending | pending |

No key generation, PEM download, signing, credential probe, token request,
grant, selector change, source enrollment or Hive installation follows this
worksheet automatically. The key import exception and custody procedure
require independent authorization. The target broker must retain the App JWT.
A future source review must bind both actual identities and providers.
Keep LIVE_ENABLED false. Never include secrets or raw responses in evidence.

[Registration](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/registering-a-github-app)
· [Installation](https://docs.github.com/en/apps/using-github-apps/installing-your-own-github-app)
· [Key handling](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/managing-private-keys-for-github-apps)
· [Broker and qualification gates](qualification.md)
