"use client";

// Equipment — what the business owns and keeps for years: machines, the pitch,
// lights, goals, the fridge. Three questions an owner actually has:
//   * What do I own, and what is it worth now?
//   * What needs attention — a service, a warranty about to end, a repair?
//   * What should I be putting aside so replacing it is not a shock?
//
// The value shown is a plain straight-line estimate over the item's expected
// life. It is for the owner's planning; depreciation for tax is the
// accountant's to work out.

import { useCallback, useEffect, useMemo, useState } from "react";
import Sheet from "@/app/components/Sheet";
import NotReady from "@/app/components/NotReady";
import BranchSelect from "@/app/components/BranchSelect";
import { extractFrappeError, NOT_READY } from "@/lib/frappe";
import { shortDate, todayString } from "@/lib/slots";
import type {
  Capabilities,
  EquipmentDetail,
  EquipmentItem,
  EquipmentList,
} from "@/lib/types";

const PAYMENT_MODES = ["Cash", "UPI", "Card", "Bank Transfer", "Online"];
const SUGGESTED = [
  "Cardio machines",
  "Strength machines",
  "Free weights",
  "Pitch and turf",
  "Lighting",
  "Goals and nets",
  "Sports gear",
  "Fridge and vending",
  "Furniture",
  "Electronics",
  "Other",
];

function rs(value: number): string {
  return `₹${Math.round(value).toLocaleString("en-IN")}`;
}

async function readError(res: Response): Promise<string> {
  const body = await res.json().catch(() => null);
  return extractFrappeError(body ?? {}) ?? `Something went wrong (${res.status}).`;
}

async function act(fields: Record<string, unknown>): Promise<string | null> {
  const res = await fetch("/api/equipment", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(fields),
  });
  return res.ok ? null : await readError(res);
}

function ModeButtons({ mode, onChange }: { mode: string; onChange: (m: string) => void }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {PAYMENT_MODES.map((m) => (
        <button
          key={m}
          type="button"
          onClick={() => onChange(m)}
          aria-pressed={mode === m}
          className={`px-3 min-h-[36px] rounded-lg text-[13px] border transition-colors ${
            mode === m
              ? "border-[#34D399] text-[#34D399] bg-[#34D399]/[0.08]"
              : "border-[#232D28] text-[#8A9791] hover:text-[#E6EDEA]"
          }`}
        >
          {m}
        </button>
      ))}
    </div>
  );
}

// ── Add or edit an item ─────────────────────────────────────────────────────

function ItemSheet({
  item,
  categories,
  onClose,
  onDone,
}: {
  item: EquipmentItem | null;
  categories: string[];
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const isNew = !item;
  const [name, setName] = useState(item?.equipment_name ?? "");
  const [category, setCategory] = useState(item?.category ?? "");
  const [qty, setQty] = useState(String(item?.quantity ?? 1));
  const [isAsset, setIsAsset] = useState(item ? item.is_asset === 1 : true);
  const [boughtOn, setBoughtOn] = useState(item?.purchase_date ?? todayString());
  const [cost, setCost] = useState(item?.purchase_cost ? String(item.purchase_cost) : "");
  const [vendor, setVendor] = useState(item?.vendor ?? "");
  const [serial, setSerial] = useState(item?.serial_no ?? "");
  const [warranty, setWarranty] = useState(item?.warranty_until ?? "");
  const [serviceEvery, setServiceEvery] = useState(
    item?.service_every_days ? String(item.service_every_days) : ""
  );
  const [life, setLife] = useState(String(item?.useful_life_years ?? 5));
  const [branch, setBranch] = useState(item?.branch ?? "");
  // Bought just now: put the payment in the books. Already owned: just list it.
  const [record, setRecord] = useState(true);
  const [mode, setMode] = useState("Cash");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const costNumber = Number(cost) || 0;
  const options = Array.from(new Set([...categories, ...SUGGESTED]));
  // Once the purchase is in the books, what it cost and when cannot be rewritten here.
  const inBooks = !!item?.purchase_expense;

  async function save() {
    setError(null);
    if (!name.trim()) {
      setError("What is it? Give it a name.");
      return;
    }
    setBusy(true);
    const failed = await act({
      action: "save",
      ...(item ? { name: item.name } : {}),
      equipment_name: name.trim(),
      category: category.trim() || null,
      quantity: Number(qty) || 1,
      is_asset: isAsset ? 1 : 0,
      purchase_date: boughtOn || null,
      purchase_cost: costNumber,
      vendor: vendor.trim() || null,
      serial_no: serial.trim() || null,
      warranty_until: warranty || null,
      service_every_days: Number(serviceEvery) || 0,
      useful_life_years: Number(life) || 5,
      // Saving rewrites the whole record, so the fields this form does not show
      // are handed back unchanged rather than silently cleared.
      ...(item
        ? {
            next_service_on: item.next_service_on ?? null,
            facility: item.facility ?? null,
            notes: item.notes ?? null,
          }
        : {}),
      ...(branch ? { branch_name: branch } : {}),
      ...(isNew ? { record_purchase: record && costNumber > 0 ? 1 : 0, payment_mode: mode } : {}),
    });
    setBusy(false);
    if (failed) setError(failed);
    else onDone(isNew ? `${name.trim()} added.` : `${name.trim()} saved.`);
  }

  return (
    <Sheet
      open
      title={isNew ? "Add equipment" : item.equipment_name}
      onClose={onClose}
      error={error}
      footer={
        <button
          type="button"
          disabled={busy}
          onClick={save}
          className="ng-btn ng-btn-primary w-full !min-h-[48px] text-[15px]"
        >
          {busy ? "Saving…" : isNew ? "Add it" : "Save"}
        </button>
      }
    >
      <div className="flex flex-col gap-4">
        <div className="grid grid-cols-3 gap-3">
          <div className="col-span-2">
            <label className="ng-label" htmlFor="eq-name">
              What it is
            </label>
            <input
              id="eq-name"
              className="ng-input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Treadmill, floodlight, goal post…"
              autoComplete="off"
            />
          </div>
          <div>
            <label className="ng-label" htmlFor="eq-qty">
              How many
            </label>
            <input
              id="eq-qty"
              className="ng-input font-mono"
              inputMode="numeric"
              value={qty}
              onChange={(e) => setQty(e.target.value)}
            />
          </div>
        </div>

        <div>
          <label className="ng-label" htmlFor="eq-cat">
            Kind
          </label>
          <input
            id="eq-cat"
            className="ng-input"
            list="eq-categories"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            placeholder="Pick one or type your own"
            autoComplete="off"
          />
          <datalist id="eq-categories">
            {options.map((c) => (
              <option key={c} value={c} />
            ))}
          </datalist>
        </div>

        <div className="flex rounded-lg border border-[#232D28] overflow-hidden">
          {[
            { v: true, t: "Kept for years", s: "machines, lights, the pitch" },
            { v: false, t: "Wears out fast", s: "balls, bibs, cones" },
          ].map((o) => (
            <button
              key={o.t}
              type="button"
              onClick={() => setIsAsset(o.v)}
              disabled={inBooks}
              aria-pressed={isAsset === o.v}
              className={`flex-1 px-3 py-2.5 text-left border-l border-[#232D28] first:border-l-0 transition-colors ${
                isAsset === o.v
                  ? "bg-[#34D399]/[0.08] shadow-[inset_0_0_0_1px_#34D399]"
                  : ""
              }`}
            >
              <span
                className={`block text-sm ${isAsset === o.v ? "text-[#34D399]" : "text-[#E6EDEA]"}`}
              >
                {o.t}
              </span>
              <span className="block text-xs text-[#8A9791]">{o.s}</span>
            </button>
          ))}
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="ng-label" htmlFor="eq-cost">
              What it cost{Number(qty) > 1 ? " in all" : ""}
            </label>
            <input
              id="eq-cost"
              className="ng-input font-mono"
              inputMode="decimal"
              value={cost}
              onChange={(e) => setCost(e.target.value)}
              placeholder="0"
              disabled={inBooks}
            />
          </div>
          <div>
            <label className="ng-label" htmlFor="eq-date">
              Bought on
            </label>
            <input
              id="eq-date"
              type="date"
              className="ng-input [color-scheme:dark]"
              value={boughtOn}
              onChange={(e) => setBoughtOn(e.target.value)}
              disabled={inBooks}
            />
          </div>
          {inBooks && (
            <p className="col-span-2 text-xs text-[#8A9791] -mt-1">
              The purchase is in the books, so the cost and date are fixed here.
            </p>
          )}
          <div className="col-span-2">
            <label className="ng-label" htmlFor="eq-vendor">
              Bought from
            </label>
            <input
              id="eq-vendor"
              className="ng-input"
              value={vendor}
              onChange={(e) => setVendor(e.target.value)}
              placeholder="Optional"
              autoComplete="off"
            />
          </div>
        </div>

        {isNew && costNumber > 0 && (
          <div className="rounded-lg bg-[#0F1512] p-3.5 flex flex-col gap-3">
            <label className="flex items-start gap-3 cursor-pointer">
              <input
                type="checkbox"
                checked={record}
                onChange={(e) => setRecord(e.target.checked)}
                className="mt-0.5 w-4 h-4 accent-[#34D399]"
              />
              <span>
                <span className="block text-sm text-[#E6EDEA]">
                  I am paying for it now — put {rs(costNumber)} in the books
                </span>
                <span className="block text-xs text-[#8A9791]">
                  Untick for things you already owned; they are just listed.
                </span>
              </span>
            </label>
            {record && (
              <div>
                <span className="ng-label">Paid by</span>
                <ModeButtons mode={mode} onChange={setMode} />
              </div>
            )}
          </div>
        )}

        {isAsset && (
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="ng-label" htmlFor="eq-life">
                Should last (years)
              </label>
              <input
                id="eq-life"
                className="ng-input font-mono"
                inputMode="decimal"
                value={life}
                onChange={(e) => setLife(e.target.value)}
              />
            </div>
            <div>
              <label className="ng-label" htmlFor="eq-service">
                Service every (days)
              </label>
              <input
                id="eq-service"
                className="ng-input font-mono"
                inputMode="numeric"
                value={serviceEvery}
                onChange={(e) => setServiceEvery(e.target.value)}
                placeholder="No reminder"
              />
            </div>
            <div>
              <label className="ng-label" htmlFor="eq-warranty">
                Warranty until
              </label>
              <input
                id="eq-warranty"
                type="date"
                className="ng-input [color-scheme:dark]"
                value={warranty}
                onChange={(e) => setWarranty(e.target.value)}
              />
            </div>
            <div>
              <label className="ng-label" htmlFor="eq-serial">
                Serial / tag
              </label>
              <input
                id="eq-serial"
                className="ng-input font-mono"
                value={serial}
                onChange={(e) => setSerial(e.target.value)}
                placeholder="Optional"
                autoComplete="off"
              />
            </div>
          </div>
        )}

        <BranchSelect value={branch} onChange={setBranch} />
      </div>
    </Sheet>
  );
}

// ── One item: history, service, status ──────────────────────────────────────

function DetailSheet({
  item,
  isOwner,
  onEdit,
  onClose,
  onDone,
}: {
  item: EquipmentItem;
  isOwner: boolean;
  onEdit: () => void;
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const [view, setView] = useState<"detail" | "service" | "sell">("detail");
  const [detail, setDetail] = useState<EquipmentDetail | null>(null);
  const [kind, setKind] = useState<"Service" | "Repair">("Service");
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(todayString());
  const [mode, setMode] = useState("Cash");
  const [vendor, setVendor] = useState("");
  const [notes, setNotes] = useState("");
  const [sold, setSold] = useState(true);
  const [saleAmount, setSaleAmount] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      const res = await fetch(`/api/equipment?item=${encodeURIComponent(item.name)}`);
      if (res.ok) setDetail((await res.json()) as EquipmentDetail | null);
    })();
  }, [item.name]);

  async function run(fields: Record<string, unknown>, message: string) {
    setBusy(true);
    setError(null);
    const failed = await act(fields);
    setBusy(false);
    if (failed) setError(failed);
    else onDone(message);
  }

  const amountNumber = Number(amount) || 0;
  const working = item.status === "In use" || item.status === "Under repair";

  const footer =
    view === "detail" ? (
      working ? (
        <div className="flex flex-col gap-2">
          <button
            type="button"
            className="ng-btn ng-btn-primary w-full !min-h-[48px] text-[15px]"
            onClick={() => setView("service")}
          >
            Log a service or repair
          </button>
          {isOwner && (
            <div className="grid grid-cols-3 gap-2">
              <button
                type="button"
                className="ng-btn ng-btn-secondary"
                disabled={busy}
                onClick={() =>
                  run(
                    {
                      action: "status",
                      equipment: item.name,
                      status: item.status === "Under repair" ? "In use" : "Under repair",
                    },
                    item.status === "Under repair"
                      ? `${item.equipment_name} is back in use.`
                      : `${item.equipment_name} marked as under repair.`
                  )
                }
              >
                {item.status === "Under repair" ? "Back in use" : "Out of order"}
              </button>
              <button type="button" className="ng-btn ng-btn-secondary" onClick={onEdit}>
                Edit
              </button>
              <button type="button" className="ng-btn ng-btn-danger" onClick={() => setView("sell")}>
                Gone
              </button>
            </div>
          )}
        </div>
      ) : undefined
    ) : view === "service" ? (
      <button
        type="button"
        disabled={busy}
        className="ng-btn ng-btn-primary w-full !min-h-[48px] text-[15px]"
        onClick={() =>
          run(
            {
              action: "service",
              equipment: item.name,
              kind,
              amount: amountNumber,
              service_date: date,
              payment_mode: mode,
              vendor: vendor.trim() || null,
              notes: notes.trim() || null,
            },
            amountNumber > 0
              ? `${kind} logged — ${rs(amountNumber)} recorded as spent.`
              : `${kind} logged.`
          )
        }
      >
        {busy ? "Saving…" : amountNumber > 0 ? `Log it · ${rs(amountNumber)}` : "Log it"}
      </button>
    ) : (
      <button
        type="button"
        disabled={busy}
        className="ng-btn ng-btn-danger w-full !min-h-[48px] text-[15px]"
        onClick={() =>
          run(
            {
              action: "status",
              equipment: item.name,
              status: sold ? "Sold" : "Retired",
              on_date: date,
              sale_amount: sold && item.is_asset === 1 ? Number(saleAmount) || 0 : 0,
              payment_mode: mode,
            },
            sold ? `${item.equipment_name} marked as sold.` : `${item.equipment_name} retired.`
          )
        }
      >
        {busy ? "Saving…" : sold ? "Mark as sold" : "Retire it"}
      </button>
    );

  return (
    <Sheet
      open
      title={item.equipment_name}
      subtitle={[item.category, item.quantity > 1 ? `${item.quantity} of them` : null, item.status]
        .filter(Boolean)
        .join(" · ")}
      onClose={onClose}
      error={error}
      footer={footer}
    >
      <div className="flex flex-col gap-4">
        {view !== "detail" && (
          <button
            type="button"
            className="self-start text-[13px] text-[#8A9791] hover:text-[#E6EDEA]"
            onClick={() => {
              setView("detail");
              setError(null);
            }}
          >
            ‹ Back
          </button>
        )}

        {view === "detail" && (
          <>
            <div className="grid grid-cols-3 gap-2">
              {[
                { k: "Cost", v: rs(item.purchase_cost), tone: "text-[#E6EDEA]" },
                { k: "Worth about", v: rs(item.book_value), tone: "text-[#34D399]" },
                {
                  k: "Repairs",
                  v: rs(item.repairs_total),
                  tone: item.repairs_total > 0 ? "text-[#FBBF24]" : "text-[#8A9791]",
                },
              ].map((x) => (
                <div key={x.k} className="rounded-lg bg-[#0F1512] px-3 py-3">
                  <div className="ng-kicker">{x.k}</div>
                  <div className={`font-mono text-lg mt-1 ${x.tone}`}>{x.v}</div>
                </div>
              ))}
            </div>
            {item.attention.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {item.attention.map((a) => (
                  <span key={a} className="ng-tag ng-tag-warn">
                    {a}
                  </span>
                ))}
              </div>
            )}
            <dl className="flex flex-col gap-2 text-sm">
              {[
                ["Bought", item.purchase_date ? shortDate(item.purchase_date) : null],
                ["From", item.vendor],
                ["Warranty until", item.warranty_until ? shortDate(item.warranty_until) : null],
                ["Next service", item.next_service_on ? shortDate(item.next_service_on) : null],
                ["Serial / tag", item.serial_no],
                [
                  "To replace it, set aside",
                  item.monthly_reserve > 0 ? `${rs(item.monthly_reserve)} a month` : null,
                ],
              ]
                .filter(([, v]) => v)
                .map(([k, v]) => (
                  <div key={k} className="flex items-center justify-between gap-3">
                    <dt className="text-[#8A9791]">{k}</dt>
                    <dd className="text-[#E6EDEA] text-right">{v}</dd>
                  </div>
                ))}
            </dl>
            {detail && detail.history.length > 0 && (
              <div>
                <div className="ng-kicker mb-2">History</div>
                <ul className="rounded-lg bg-[#0F1512]">
                  {detail.history.map((h, i) => (
                    <li
                      key={`${h.date}-${h.kind}-${i}`}
                      className="flex items-center gap-3 px-3 py-2.5 border-b border-[#E6EDEA]/[0.05] last:border-b-0"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="text-sm text-[#E6EDEA]">{h.kind}</div>
                        <div className="text-xs text-[#8A9791] truncate">
                          {[shortDate(h.date), h.vendor, h.notes].filter(Boolean).join(" · ")}
                        </div>
                      </div>
                      {h.amount > 0 && (
                        <span className="font-mono text-sm text-[#E6EDEA]">{rs(h.amount)}</span>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </>
        )}

        {view === "service" && (
          <>
            <div className="flex rounded-lg border border-[#232D28] overflow-hidden">
              {(["Service", "Repair"] as const).map((k) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setKind(k)}
                  aria-pressed={kind === k}
                  className={`flex-1 min-h-[44px] text-sm border-l border-[#232D28] first:border-l-0 ${
                    kind === k
                      ? "text-[#34D399] bg-[#34D399]/[0.08] shadow-[inset_0_0_0_1px_#34D399]"
                      : "text-[#8A9791]"
                  }`}
                >
                  {k === "Service" ? "Routine service" : "Repair"}
                </button>
              ))}
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="ng-label" htmlFor="sv-amount">
                  What it cost
                </label>
                <input
                  id="sv-amount"
                  className="ng-input font-mono"
                  inputMode="decimal"
                  value={amount}
                  onChange={(e) => setAmount(e.target.value)}
                  placeholder="0 if free"
                />
              </div>
              <div>
                <label className="ng-label" htmlFor="sv-date">
                  Done on
                </label>
                <input
                  id="sv-date"
                  type="date"
                  className="ng-input [color-scheme:dark]"
                  value={date}
                  onChange={(e) => setDate(e.target.value || todayString())}
                />
              </div>
            </div>
            {amountNumber > 0 && (
              <div>
                <span className="ng-label">Paid by</span>
                <ModeButtons mode={mode} onChange={setMode} />
              </div>
            )}
            <div>
              <label className="ng-label" htmlFor="sv-vendor">
                Done by
              </label>
              <input
                id="sv-vendor"
                className="ng-input"
                value={vendor}
                onChange={(e) => setVendor(e.target.value)}
                placeholder="Optional"
                autoComplete="off"
              />
            </div>
            <div>
              <label className="ng-label" htmlFor="sv-notes">
                What was done
              </label>
              <input
                id="sv-notes"
                className="ng-input"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Belt replaced, bulbs changed…"
              />
            </div>
          </>
        )}

        {view === "sell" && (
          <>
            <div className="flex rounded-lg border border-[#232D28] overflow-hidden">
              {[
                { v: true, t: "Sold it" },
                { v: false, t: "Scrapped or gave away" },
              ].map((o) => (
                <button
                  key={o.t}
                  type="button"
                  onClick={() => setSold(o.v)}
                  aria-pressed={sold === o.v}
                  className={`flex-1 min-h-[44px] text-sm border-l border-[#232D28] first:border-l-0 ${
                    sold === o.v
                      ? "text-[#34D399] bg-[#34D399]/[0.08] shadow-[inset_0_0_0_1px_#34D399]"
                      : "text-[#8A9791]"
                  }`}
                >
                  {o.t}
                </button>
              ))}
            </div>
            {sold && item.is_asset !== 1 && (
              <p className="text-xs text-[#8A9791]">
                Small gear is not carried in the books, so there is no sale amount to enter.
              </p>
            )}
            {sold && item.is_asset === 1 && (
              <>
                <div>
                  <label className="ng-label" htmlFor="sl-amount">
                    Sold for
                  </label>
                  <input
                    id="sl-amount"
                    className="ng-input font-mono"
                    inputMode="decimal"
                    value={saleAmount}
                    onChange={(e) => setSaleAmount(e.target.value)}
                    placeholder="0"
                  />
                </div>
                <div>
                  <span className="ng-label">Received by</span>
                  <ModeButtons mode={mode} onChange={setMode} />
                </div>
                <p className="text-xs text-[#8A9791]">
                  The money goes into the books but is not counted as income, so Profit First
                  is not inflated by it. Your accountant settles the gain or loss at year end.
                </p>
              </>
            )}
          </>
        )}
      </div>
    </Sheet>
  );
}

// ── The register ────────────────────────────────────────────────────────────

export default function EquipmentPage() {
  const [data, setData] = useState<EquipmentList | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isOwner, setIsOwner] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [showGone, setShowGone] = useState(false);
  // undefined = closed, null = adding, an item = editing it.
  const [editing, setEditing] = useState<EquipmentItem | null | undefined>(undefined);
  const [open, setOpen] = useState<EquipmentItem | null>(null);

  const load = useCallback(async (all: boolean) => {
    const res = await fetch(`/api/equipment${all ? "?all=1" : ""}`);
    if (!res.ok) {
      setError(await readError(res));
    } else {
      setError(null);
      const body = (await res.json()) as EquipmentList | null;
      setData(body && Array.isArray(body.items) ? body : null);
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    (async () => {
      await load(showGone);
    })();
  }, [load, showGone]);

  useEffect(() => {
    (async () => {
      const res = await fetch("/api/capabilities");
      if (!res.ok) return;
      const body = (await res.json()) as { message?: Capabilities };
      setIsOwner(!!body.message?.can_manage_finance);
    })();
  }, []);

  const items = useMemo(() => data?.items ?? [], [data]);
  const groups = useMemo(() => {
    const by = new Map<string, EquipmentItem[]>();
    for (const it of items) {
      const key = it.category || "Other";
      by.set(key, [...(by.get(key) ?? []), it]);
    }
    return [...by.entries()].sort((a, b) => a[0].localeCompare(b[0]));
  }, [items]);

  if (error === NOT_READY) {
    return (
      <NotReady
        what="Equipment"
        purpose="A register of what you own — machines, the pitch, lights, gear — with service reminders and what to set aside to replace each one."
      />
    );
  }

  const totals = data?.totals;
  const needing = items.filter((i) => i.attention.length > 0);

  function done(message: string) {
    setEditing(undefined);
    setOpen(null);
    setNotice(message);
    load(showGone);
  }

  return (
    <div className="flex flex-col gap-4 sm:gap-6">
      <div className="flex items-end justify-between gap-3 flex-wrap">
        <div>
          <div className="text-xs text-[#8A9791] mb-1">Setup</div>
          <h1 className="text-[24px] sm:text-[28px] font-medium text-[#E6EDEA] leading-tight">
            Equipment
          </h1>
          <p className="text-[13px] text-[#8A9791] mt-0.5 max-w-[52ch]">
            What you own, what needs attention, and what to put aside to replace it.
          </p>
        </div>
        {isOwner && (
          <button type="button" className="ng-btn ng-btn-primary" onClick={() => setEditing(null)}>
            <span aria-hidden="true" className="text-base leading-none">+</span> Add equipment
          </button>
        )}
      </div>

      {notice && (
        <div role="status" className="px-4 py-3 rounded-lg bg-[#34D399]/[0.1] text-sm text-[#D1FAE5]">
          {notice}
        </div>
      )}
      {error && (
        <div role="alert" className="px-4 py-3 rounded-lg bg-[#F87171]/[0.1] text-sm text-[#F87171]">
          {error}
        </div>
      )}

      {totals && items.length > 0 && (
        <section className="ng-hero grid grid-cols-2 sm:grid-cols-4 gap-x-4 gap-y-5 p-4 sm:px-[26px] sm:py-[22px]">
          {[
            {
              k: "You own",
              v: rs(totals.cost),
              n: `${totals.count} ${totals.count === 1 ? "item" : "items"}, at cost`,
              tone: "text-[#E6EDEA]",
            },
            { k: "Worth about", v: rs(totals.book_value), n: "today, roughly", tone: "text-[#34D399]" },
            {
              k: "Set aside",
              v: rs(totals.monthly_reserve),
              n: "a month, to replace it all in time",
              tone: "text-[#E6EDEA]",
            },
            {
              k: "Needs attention",
              v: String(totals.attention),
              n: totals.attention > 0 ? "service, warranty or repair" : "nothing due",
              tone: totals.attention > 0 ? "text-[#FBBF24]" : "text-[#8A9791]",
            },
          ].map((x) => (
            <div key={x.k} className="flex flex-col gap-1.5 min-w-0">
              <div className="ng-kicker">{x.k}</div>
              <div className={`font-mono text-[22px] sm:text-[26px] leading-none ${x.tone}`}>
                {x.v}
              </div>
              <div className="text-xs text-[#8A9791]">{x.n}</div>
            </div>
          ))}
        </section>
      )}

      {!loading && !error && items.length === 0 && (
        <div className="ng-card flex flex-col items-center gap-3 px-6 py-14 text-center">
          <div className="text-[15px] text-[#E6EDEA]">Nothing listed yet</div>
          <p className="text-[13px] text-[#8A9791] max-w-[46ch]">
            Start with the few expensive things — the ones that would hurt to replace without
            warning. Things you already own are simply listed; nothing is charged again.
          </p>
          {isOwner && (
            <button type="button" className="ng-btn ng-btn-primary mt-1" onClick={() => setEditing(null)}>
              Add your first item
            </button>
          )}
        </div>
      )}

      {needing.length > 0 && (
        <section className="ng-card overflow-hidden">
          <div className="px-4 py-3.5 border-b border-[#232D28] text-[15px] font-medium text-[#E6EDEA]">
            Needs attention
          </div>
          <ul>
            {needing.map((it) => (
              <li key={it.name} className="border-b border-[#E6EDEA]/[0.05] last:border-b-0">
                <button
                  type="button"
                  onClick={() => setOpen(it)}
                  className="w-full flex items-center gap-3 px-4 py-3 min-h-[56px] text-left hover:bg-[#E6EDEA]/[0.04]"
                >
                  <span className="min-w-0 flex-1 text-sm text-[#E6EDEA] truncate">
                    {it.equipment_name}
                  </span>
                  <span className="ng-tag ng-tag-warn">{it.attention[0]}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {groups.map(([category, rows]) => (
        <section key={category} className="ng-card overflow-hidden">
          <div className="flex items-baseline gap-3 px-4 py-3.5 border-b border-[#232D28]">
            <h2 className="text-[15px] font-medium text-[#E6EDEA]">{category}</h2>
            <span className="font-mono text-xs text-[#8A9791] ml-auto">
              {rs(rows.reduce((s, r) => s + r.purchase_cost, 0))}
            </span>
          </div>
          <ul>
            {rows.map((it) => (
              <li key={it.name} className="border-b border-[#E6EDEA]/[0.05] last:border-b-0">
                <button
                  type="button"
                  onClick={() => setOpen(it)}
                  className="w-full flex items-center gap-3 px-4 py-3 min-h-[60px] text-left hover:bg-[#E6EDEA]/[0.04]"
                >
                  <span className="min-w-0 flex-1">
                    <span className="block text-[15px] text-[#E6EDEA] truncate">
                      {it.equipment_name}
                      {it.quantity > 1 && (
                        <span className="font-mono text-xs text-[#8A9791] ml-2">× {it.quantity}</span>
                      )}
                    </span>
                    <span className="block text-xs text-[#8A9791] truncate">
                      {[
                        it.purchase_date ? `bought ${shortDate(it.purchase_date)}` : null,
                        it.is_asset ? `cost ${rs(it.purchase_cost)}` : "counted, not valued",
                        it.branch,
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  </span>
                  {it.status !== "In use" && (
                    <span className={`ng-tag ${it.status === "Under repair" ? "ng-tag-warn" : ""}`}>
                      {it.status}
                    </span>
                  )}
                  {it.is_asset === 1 && it.status === "In use" && (
                    <span className="font-mono text-sm text-[#E6EDEA] text-right">
                      {rs(it.book_value)}
                      <span className="block text-[10px] text-[#8A9791]">now</span>
                    </span>
                  )}
                </button>
              </li>
            ))}
          </ul>
        </section>
      ))}

      {(items.length > 0 || showGone) && (
        <label className="flex items-center gap-2 text-[13px] text-[#8A9791] cursor-pointer self-start">
          <input
            type="checkbox"
            checked={showGone}
            onChange={(e) => {
              setLoading(true);
              setShowGone(e.target.checked);
            }}
            className="w-4 h-4 accent-[#34D399]"
          />
          Show what has been sold or retired
        </label>
      )}

      {editing !== undefined && (
        <ItemSheet
          key={editing?.name ?? "new"}
          item={editing}
          categories={data?.categories ?? []}
          onClose={() => setEditing(undefined)}
          onDone={done}
        />
      )}
      {open && editing === undefined && (
        <DetailSheet
          key={open.name}
          item={open}
          isOwner={isOwner}
          onEdit={() => setEditing(open)}
          onClose={() => setOpen(null)}
          onDone={done}
        />
      )}
    </div>
  );
}
