# Juntagrico 2.1 behavior review

Step 4 completed, 2026-11-28. The user approved the three policy decisions below.
Wording, documents, and permission handling describe the planned compatibility
work for the implementation step. The settings and compatibility changes were
implemented in step 5; the restored upgrade database was migrated in step 7.

Sources: the [upgrade guide](https://juntagrico.org/juntagrico-2-1-upgrade-anleitung/),
the [release notes](https://juntagrico.org/juntagrico-2-1-was-ist-neu/), verified
2.1.1 package source, and the private read-only 2.0 baseline.

## 1. Membership handling — approved

Keep memberships enabled, requiring one personally held share, with zero extra
membership fee and non-cumulative share counting. A normal subscription that
requires one share plus a membership requiring one share still needs one share,
not two. Keep the current timezone behavior.

Approved: use explicit membership activation/deactivation by staff
(`MEMBERSHIP['sync_shares']=False`). New applicants request membership in the new
signup step; staff confirms acceptance separately. Recording a share payment or
refund does not by itself decide membership status. The responsible staff will
need access to the new membership administration and will have an additional
administration step.

Cancellation withdrawals also require staff review. Approved during regression
review: show contact details and leave canceled memberships unchanged when they
end today, in the future, or have no end date. Do not clear historical activation
dates or silently remove cancellation/end dates. The member sends their request
to the members' administration by email; this minimal flow does not create a
separate approval queue. Once the old membership ended before today, rejoining
creates a new pending membership for normal staff activation.

This setting does not change upstream's initial data migration. It is expected to
create 228 memberships: 55 have already ended, and 40 accounts have only unpaid
shares. Another 115 accounts receive no membership. Unpaid-share and historical
records should be reviewed after migration; do not automatically reclassify or
delete them in this upgrade. The 115 accounts remain accounts; they are not
missing records. Existing login/subscription data is retained.

Keep regular subscription types membership-required. Keep account-only signup
membership-required, matching the old membership application. Staff accounts
can still be managed separately; account and cooperative membership are distinct.

## 2. Trial rules — approved

There are five visible trial types, each lasting 28 days and requiring zero shares
at the subscription-type level. Current signup nevertheless orders one unpaid
share because the global minimum is one. The SoliLa text explicitly waives payment
during the trial; it does not currently prevent the share order or membership
application.

Approved: preserve that behavior for this upgrade. Trials remain
membership-required and keep the one unpaid share order, without requiring
payment during the trial. Membership application is distinct from staff activation.

## 3. Wording — implemented in step 5

Use `defaults.german(...)` to preserve SoliLa's nouns and generate correct German
sentence fragments:

| Meaning | Wording |
| --- | --- |
| Login account | Konto / Konten |
| Cooperative member | Mitglied / Mitglieder |
| Cooperative membership | Mitgliedschaft / Mitgliedschaften |
| Subscription | Abo / Abos |
| Co-subscriber | Mitabonnent / Mitabonnenten |
| Share | Anteilschein / Anteilscheine |
| Work assignment | Arbeitseinsatz / Arbeitseinsätze |
| Depot | Depot / Depots |
| Subscription price | Betriebsbeitrag |

Keep "Interessiert an der SoliLa?", the existing participation wording, the share
capital/refund explanation, the 200 CHF share value, bank details, contact address,
and the welcome message. Move membership-specific explanations into the new
membership/share steps rather than implying that creating an account already
makes someone a cooperative member. Retain the approved trial payment exception.
Its final wording must not imply that all obligations disappear during a trial.

Use the new currency-format setting consistently, preserving amounts. Adapt the
share email to the new formatter. Correct the custom welcome template's context
from `member` to `recipient`; otherwise the confirmation link would be broken
through 2.1's actual sender. Add coverage through that sender.

## 4. Documents — implemented in step 5

Keep the existing statutes URL. Show the statutes link at initial account signup
as today, and at the membership step where 2.1 records acceptance. Declare that
URL once in `DOCUMENTS`, with tags `account-signup membership-signup-accept account
subscription`, and clear the legacy `BYLAWS` setting. This avoids double
declarations and 2.1.1's repeated-lookup mutation when a `DOCUMENTS` list is combined
with a legacy URL setting. Source-level execution of the reviewed helper confirmed
one initial link, one membership acceptance link, no initial acceptance checkbox,
and stable repeated lookups. Keep the currently empty business-regulation/FAQ
settings empty. No extra documents or membership fees are introduced.

## 5. Automatic notifications — approved

Approved: initially disable only the four newly introduced emails:

- `membership_activated`
- `membership_deactivated`
- `subscription_activated`
- `subscription_deactivated`

This preserves current activation/deactivation communication practices. Existing
welcome, confirmation, share-order, signup/admin, and job notifications stay in
place. Co-subscriber invitation/acceptance/rejection emails are part of 2.1's new
consent flow and must work. Staging continues to discard all outgoing email.

Implemented permission migration (not yet applied to the restored copy): preserve the existing account notification rights,
and give their exact current user/group holders the corresponding new membership
request/cancellation notification rights. Existing account view/change grants
likewise map to membership view/change grants for the same users and groups.
The baseline has one effective holder
(through one group) for each old notification right. Review access to the new
membership lists/actions for the staff responsible for them. Keep existing bulk
email grants; leave the new "all accounts", "all memberships", and global job
message permissions unassigned unless specifically needed. Existing superusers
retain their implicit full access.

## Implementation boundary

The three policy decisions are implemented on the upgrade branch. Eleven focused
compatibility tests passed on disposable SQLite, and database-free page rendering,
startup, static collection, and the read-only migration plan were checked.
Step 6 subsequently adapted the full suite and migration comparator: 97 tests pass
on both disposable SQLite and PostgreSQL 18. It found and fixed upstream refund
behavior that ignored manual membership handling, shared invitation-form helper
state that could disable later signup CSRF, and duplicate template loading.
Step 7 backed up and migrated only `juntagrico_upgrade_21`. All 14 pending
migrations applied, and the read-only comparison passed against the 2.0 baseline
and the exact 228-membership mapping. All 713 job times are unchanged. The five
non-target databases retain identical schemas, data, and sequences. There are no
pending migrations or invalid indexes/constraints on the migrated copy.
Next review its membership records and app behavior locally and on staging before
production. Nothing has been committed, pushed, or deployed.
