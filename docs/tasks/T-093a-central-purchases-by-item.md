# T-093a — Warehouse stage 2, first half: central purchases by item

| Field | Value |
|---|---|
| Status | review |
| Requested by | Owner, 1405/10/04 (2026-12-25) — written by the owner directly (no PM draft) |
| Approved by | Owner, 1405/10/04 (2026-12-25) (the request itself) |
| Implementer | Claude Code |
| Branch | feature/shahin-central-account-files |
| Tag | none (version label stays 1.8) |
| Related | D-110 (this task), D-108 (T-092 stage 1), D-094 (T-075 central purchase), D-104 (T-088), D-106 (T-090 owner delete) |

## 1. Goal
Items get a group (cold / additive) and a buying unit; owner-only additive rows per cold item; «ثبت خرید» for the
central manager — one purchase = one supplier invoice entry, never a payment; latest purchase price stored on branch
invoice lines; 25 % lock; packs from the yield; «second output»; goods and debt always together. No stock pages
(T-093b); the data is ready for them.

## 2. Acceptance criteria
The owner's prompt, parts A (1–4), B (5–13), C (14–17) and «Finish» — see D-110 in docs/WORKLOG.md and
docs/BUSINESS_RULES.md.

## 3. Implementation report (Claude Code)
* Models: `warehouse.Item.group` / `buy_unit` / `second_output`, `VersionAdditive`, `Purchase` (OneToOne to the entry),
  `PurchaseLine`, `PurchaseDraft` (migration `warehouse/0003`); `central.CentralInvoiceLine.purchase_price_used` /
  `additives_cost_used` (migration `central/0012` + backfill of the exact version values).
* One price calculation: `warehouse.pricing.inputs_for` (page and stored line); 25 % lock `beyond_lock` (fixed in code).
* Service: `warehouse.purchases` (plan → save_purchase / void_purchase / send_to_owner / approve / reject /
  connect_line / mark_seen / yield_stats / use_yield / form_catalog / preview_json).
* Guards: `parties.services.save_entry` / `void_entry` (`goods`), `hard_delete_counterparty`, `owner.record_edit`,
  `owner.delete` (goods purchase deletable + restorable), redirects in `parties.views` and the T-075 office pages.
* Pages: «ثبت خرید» on «خرید مرکزی» (old amount-only form folded), `office:goods_edit` / `goods_void` / `goods_calc`;
  owner: additives list, item form (group, buying unit, second output, additive rows, live sum), «بازده واقعی»,
  `warehouse:pending` («در انتظار شما»).

### Small choices taken (safest option)
1. Buying units: کیلو / عدد / لیتر / بسته. The yield is «ready kg from 100 buying units»; the 12 items buy in کیلو.
2. «Second output» is stored on the item (with audit), one level only, cold items only; not versioned.
3. An item with no price type is treated as «روز» (typed, lock applies).
4. «Send to owner» saves a draft that is NOT in any debt; the owner's approval records it as the owner (special price
   marked); the central manager cannot later edit an owner-recorded purchase (existing T-075 rule).
5. The average real yield uses only CORRECTED counts (or counts typed because nothing was computed), latest 30.
6. Correction fields empty = the computed count (no hidden copy of the computed numbers is posted).
7. Live numbers come from a small read-only endpoint (`goods_calc`) so the yield never reaches the central page.
8. The supplier invoice's description lists cold item names only (additives / new names only counted), because
   branch managers can read central supplier entries (T-092b).
9. Connecting a new-name row to an item is refused when the buying units differ; a price beyond the lock is marked
   special (the owner connecting = the owner approving).
10. The edit log of a purchase is shown to the owner only.
11. Same writers as T-075 (owner, central manager, a partner on the central pages) — no access change.

## 4. Test results
See §8.

## 5. Open issues / next step
* Owner: phone + desktop look (Claude checked desktop only — the browser window could not be narrowed and the app
  refuses framing); define the additives; set «خروجی دوم» on the raw breast item; enter yields.
* T-093b: central stock pages.

## 8. Verification
* Full suite `manage.py test --parallel`: 932 run, 932 passed, 0 failed (new: `warehouse/tests_t093a.py`, 24 tests).
  Note: on this Python (3.15) a FAILING test makes the parallel runner crash («cannot pickle traceback»); the failure
  was found with a serial run (271 + 661 tests) and fixed (a stale object in a test), then the parallel run was clean.
* `manage.py check`: no issues. `makemigrations --check --dry-run`: no changes.
* Rehearsal on a copy of the dev DB (`backups/t093a-rehearsal/`): 30 balances (central per place, every counterparty
  account, every card / cash source) before = after, 0 different — honest note: in the current dev data all of them
  are zero and there is no item invoice; the line backfill is therefore covered by a test (`BackfillTests`).
  Migrations forward / back / forward OK; `check_balances --days 30`: 1676 figures, 0 different.
* Dev DB backed up to `backups/pre-T093a/` before applying the 2 migrations to `data/dev`.
* Browser (Chrome, copy of the dev DB, test users only on the copy): desktop «ثبت خرید» (live amount, total, «بازده ثبت
  نشده» message) and the owner's item page; no console errors. Phone size NOT checked: the window could not be
  narrowed and the app refuses framing (security header).

### 8b. finance-reviewer
First verdict BLOCKER (display only, no money): an owner-deleted goods purchase stayed in the «خرید مرکزی» list →
fixed (`parties.services.central_purchases` uses `hide_deleted`, test added). WARNs, all fixed: connecting a new-name row
to an item with another buying unit is refused and a price beyond the lock is marked special; the counterparty full
delete keeps the goods rows in its `before` snapshot and refuses while a goods purchase sits restorable in
«حذف‌شده‌ها»; the additives sum is no longer written into the invoice-change log snapshot; «دیدم» is audited; a reused
form token of a non-goods entry / another user's draft is refused. Money core: PASS on all owner rules 1–8.
