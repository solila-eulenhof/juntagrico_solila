# Juntagrico 2.1 compatibility inventory

Reviewed 2026-11-28. Starting commit: `d1d95bb` (Juntagrico 2.0.14).
Branch: `upgrade/juntagrico-2.1`. Target reviewed: Juntagrico 2.1.1.

This is the step 1 inventory, not an implemented upgrade. Package inspection and
dependency resolution used temporary files; the application environment and all
databases remain unchanged. No baseline tests or database migrations were run in
this step.

Sources:

- [Upgrade guide](https://juntagrico.org/juntagrico-2-1-upgrade-anleitung/)
- [What's new](https://juntagrico.org/juntagrico-2-1-was-ist-neu/)
- [Official package metadata](https://pypi.org/pypi/juntagrico/2.1.1/json)
- Source from the official 2.1.1 wheel, verified against PyPI's SHA-256 digest.

## Runtime and dependencies

| Item | Current | 2.1 finding |
| --- | --- | --- |
| Python | Project requires 3.11 | Supported; upstream requires Python >=3.11 |
| Juntagrico | 2.0.14, constrained to `~=2.0.0` | Change both dependency files to `~=2.1.0`; reviewed release is 2.1.1 |
| Django | 5.2.19 | Satisfies upstream `~=5.2.3` |
| Import/export | 4.4.6 with ODS/XLS/XLSX/YAML extras | Satisfies upstream `~=4.4.0`; retain extras |
| PostgreSQL | Existing local/hosted PostgreSQL 18 setup | No PostgreSQL major-version change required by the guide |
| Gunicorn / psycopg | 22.0.0 / 3.3.4 installed | Proposed requirements resolve without a direct conflict |
| Timezones | `USE_TZ=False`, `America/Chicago` | Preserve explicitly; timezone conversion remains separate |

An isolated `uv pip compile` of the proposed requirements, including the existing
setuptools constraint and development psycopg binary dependency, succeeds for
Python 3.11. It selects Juntagrico 2.1.1 and Django 5.2.19. This proves dependency
constraints can resolve, not that the application has passed on 2.1. Keep compatible
existing lockfile versions where possible when implementing; review transitive
changes and test them. Neither `uv.lock` nor `.venv` was changed.

## Customizations to adapt

| File or area | Finding and required action |
| --- | --- |
| `solila/settings.py`: `VOCABULARY` | Convert to `defaults.german(...)` with noun genders. Use `account` for login accounts and `member_type`/`membership` for actual membership. Review visible wording before choosing labels. |
| `templates/juntagrico/signup/member.html` | `intro_1`, `intro_2`, and `read_instructions` moved into `juntagrico/signup/snippets/intro.html`. The existing overrides will no longer affect the included snippet. `intro_with_shares` is removed from this signup step. Relocate the SoliLa wording to the appropriate account/membership/share steps. |
| `templates/juntagrico/subscription/create/select_shares.html` | Its `intro_1` override no longer matches an upstream block. Use the new share/membership introduction snippets or blocks; preserve the trial payment wording after confirming the trial policy. |
| `solila/forms.py`, `views.py`, `urls.py` | `ShareOrderForm`, `SelectSharesView`, and `cs-shares` still exist. The upstream optional `of_member` field can still clean to `None`, which is then added to an integer. Retain and test the workaround. |
| Other share forms | New membership/invitation flows also use upstream share forms, beyond our existing route override. Test blank/missing counts there and decide whether the fix must cover those paths too. `SignupManager.shares_ok()` also instantiates the upstream form directly. |
| `templates/mails/member/member_welcome.txt` | Same template mapping remains, but 2.1's actual sender supplies `recipient` instead of the old `member` context. Update email/address and confirmation-link variables; test through the real welcome notification path, not only direct template rendering. |
| `templates/mails/member/share_created.txt` | Same mapping remains. `Config.currency()` is deprecated, although still available. Adapt to the new currency/price formatting without duplicating currency or changing payment instructions. |
| `templates/welcome.html` | Template still exists; retain and test the local welcome message. |
| Rich-text filter and AppConfig registration | Upstream `common.richtext`, its template library, and `Config.using_richtext()` remain compatible by source inspection. Retain the entity/escaping regression tests. No new cleanup step is prescribed by the 2.1 guide. |
| Staging settings | Keep the staging hostname and the final dummy-email override. Test them in a fresh process as before. |
| Styling | Only the local logo rule is customized. Recheck it against 2.1's changed page layout in the browser. |

## Membership and notification decisions for step 4

Do not silently change business rules during the dependency upgrade.

- Memberships remain enabled by default. A new membership step follows co-subscriber
  selection and precedes share ordering.
- `MEMBERSHIP` defaults include one required share, non-cumulative share counting,
  `required_on_signup='if_no_sub'`, zero membership fee, and `sync_shares=True`.
  The last option synchronizes membership state when shares are saved/deleted.
  Decide whether to retain that transition behavior or use explicit administration.
- All existing subscription types receive `requires_membership=True`, including
  trial types. Review the SoliLa trial rule before changing any type.
- The separate global `REQUIRED_SHARES` still defaults to 1. Making a trial type
  exempt from membership alone does not remove that signup share requirement.
  The existing 2.0 regression expects one unpaid share for a trial.
- Co-subscribers become invitations; they accept or reject before their account,
  membership request, and share order are completed. Adapt tests that currently
  expect immediate co-subscriber account/share creation.
- Statutes move to the membership step by default. Use `DOCUMENTS` if they should
  also appear at initial signup; preserve the current statutes link.
- Four new notifications are enabled by default: `membership_activated`,
  `membership_deactivated`, `subscription_activated`, `subscription_deactivated`.
  Agree which should send before production deployment.
- Review new membership notification permissions for the administrators who should
  receive requests/cancellations, plus `manage_job_messages`,
  `can_email_all_with_membership`, and `can_email_all`. Do not automatically grant
  every new permission to existing email senders.
- `is_operations_group` is removed from current model permissions. Review its
  existing assignments when comparing permissions on the restored database.

## Database migrations: static review only

There are 13 additional migration files after the current
`0052_migrate_subscriptionsize_permission`, ending at
`0064_alter_specialroles_options`. The actual migration plan will be checked on
the isolated 2.1 database before it is applied.

The material data migration is `0053_data_580.initialize_membership`. With our
existing `ENABLE_SHARES=True`, it creates one membership for each account with a
linked user and at least one share record:

- It does not require a paid share; terminated shares also qualify for selection.
- Activation is set to the user's `date_joined.date()`, not the first payment date.
- Cancellation and deactivation dates come from the latest share cancellation and
  termination dates, unless at least one share has no corresponding date.
- Accounts without shares receive no membership in this migration.
- It has no reverse function. A complete rollback requires the matching database
  backup and previous application code.

Precompute and review the expected membership mapping from the fresh 2.0 copy,
including unpaid-share holders, former shareholders, and accounts without shares.
Compare actual results to that mapping after migration; do not assume all 343
accounts should become active members.

Other migrations add membership-required flags, account cancellation comments,
job messages, subscription identifiers, surcharges, absences, and invitation
records, and update permissions/field definitions. Subscription share requirements
become signed integers. There is no migration in this set that converts existing
job timestamps. Our custom SoliLa email-permission migration still depends on an
upstream migration present in 2.1, so retain it and verify fresh-database execution.

## Regression and baseline work for later steps

- Run the existing 61-test suite on 2.0 before changing dependencies (step 3).
- Extend `upgrade_baseline` to accept only the specifically approved local
  `juntagrico_upgrade_21` target as well as its existing target, retaining read-only
  transactions, local-host restrictions, private output, and overwrite refusal.
- Record expected membership transformations and membership-related settings.
  The current snapshot does not include the new Membership model or flags.
- Make comparison rules explicitly handle 2.0 to 2.1; the existing comparator
  only distinguishes major versions and otherwise expects identical permissions.
- Adapt signup/template tests for the new membership step and invitation lifecycle.
  Preserve the underlying trial, share-minimum, privacy, email, and timezone checks.
- Add coverage for new notification choices, membership state/paid-share behavior,
  invitation acceptance/rejection (new and existing accounts), membership permissions,
  and cancellation behavior.
- Continue testing PDFs, spreadsheets, saved mail templates, coordinator access,
  rich-text rendering, and staging email isolation on disposable databases.

## Next step

Export a fresh production SQL backup after the completed 2.0 rich-text cleanup,
preserve it privately, restore into a new `juntagrico_upgrade_21` database, and
verify all tables and sequences. Earlier production backups predate that cleanup.
No restore, migration, dependency installation, commit, push, or deployment is part
of this compatibility inventory step.
