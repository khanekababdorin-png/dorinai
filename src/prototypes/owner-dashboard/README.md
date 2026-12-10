# Owner Dashboard — Visual Prototype (sample data only)

A read-only visual prototype of the owner dashboard described in
`docs/dashboard/owner-dashboard-spec.md` (v0.1 draft).

**All numbers are fabricated sample data.** Nothing comes from Sepidz, Sepidar or any real DORIN record.

## How to view

- Double-click `index.html` to open it in a modern browser (Chrome, Edge or Firefox).
- No installation, server, database or internet connection is needed.

## Files

| File | Purpose |
|---|---|
| `index.html` | Page structure (Persian, RTL) |
| `styles.css` | Burgundy / gold / ivory theme and responsive layout |
| `sample-data.js` | **The only data source.** Sample data in the agreed shape |
| `app.js` | Read-only rendering. It derives figures from the data and never invents numbers |

## Data contract (v0.1)

`app.js` reads only `window.DORIN_DASHBOARD_DATA`. Later, a real backend can return the same
JSON shape and this prototype can be wired to it without changing the visual layer:

- `meta`: `isSample`, `reportDate`, `currency`, `thresholds` (each with a `confirmed` flag)
- `locations[]`: `id`, `name`, `type` (`branch` | `kitchen`), `nameConfirmed`
- `dailySales[branchId][]`: `date`, `status` (`complete` | `partial` | `missing`), `netSales`,
  `invoices`, `discounts`, `voids{count,amount}`, `cashDiff`, `receivedAt`, `source`, `note`
- `productSales`: `date`, `products[]`, `byBranch[branchId]` (`null` = not available)

`null` always means "unknown / not received". It is shown as "—" with a reason, never as zero.

## Not included (intentionally)

Backend, database, authentication, Sepidz/Sepidar integration, data entry, and the
sales-channel breakdown (spec section 5-⑥), which is unknown under spec item U4.
