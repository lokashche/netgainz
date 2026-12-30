"use client";

// A new business, once: what it is, its legal details, then the few steps that finish it.

import Link from "next/link";
import { useEffect, useState } from "react";
import { Choices, Loading, Problem, Title } from "@/app/components/kit";
import { extractFrappeError } from "@/lib/frappe";
import { PROPS_VERTICAL, TURF_VERTICAL, VERTICALS } from "@/lib/nav";
import { call } from "@/lib/orders";
import type { GymSettings, SetupStatus } from "@/lib/types";

const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];
const CONSTITUTIONS = ["Proprietorship", "Partnership", "LLP", "Private Limited"];
const GST = [
  { key: "yes", label: "Registered" },
  { key: "no", label: "Not registered" },
] as const;

const STEPS: Record<string, { label: string; hint: string }> = {
  branches: { label: "Branches", hint: "The first branch, Main, has been created. Rename it or add others." },
  plans: { label: "Membership plans", hint: "Plans and prices offered to members." },
  profit_first: { label: "Profit First", hint: "Enable Profit First and review the target percentages." },
  members: { label: "Members", hint: "Import existing members from a spreadsheet." },
};

const EMPTY = { vertical: "", name: "", constitution: "", month: 4, gst: null as "yes" | "no" | null, gstin: "", bank: "" };

export default function SetupPage() {
  const [status, setStatus] = useState<SetupStatus | null>(null);
  const [settings, setSettings] = useState<GymSettings | null>(null);
  const [hasAddress, setHasAddress] = useState(false);
  const [version, setVersion] = useState(0);
  const [form, setForm] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    void (async () => {
      const res = await call<{ message: SetupStatus }>("/api/setup");
      if (!alive) return;
      if (!res.data) return setError(res.error);
      const now = res.data.message;
      if (now.company) {
        const [s, b] = await Promise.all([
          call<{ data: GymSettings }>("/api/settings"),
          call<{ address?: { line?: string } }>("/api/business"),
        ]);
        if (!alive) return;
        setSettings(s.data?.data ?? null);
        setHasAddress(!!b.data?.address?.line);
      }
      setStatus(now);
    })();
    return () => {
      alive = false;
    };
  }, [version]);

  // While the accounts are being created, check again every few seconds.
  useEffect(() => {
    if (!status?.running) return;
    const t = setTimeout(() => setVersion((v) => v + 1), 4000);
    return () => clearTimeout(t);
  }, [status]);

  const set = (change: Partial<typeof EMPTY>) => {
    setForm({ ...form, ...change });
    setError(null);
  };

  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (!form.gst) return setError("Select whether the business is registered for GST.");
    setBusy(true);
    setError(null);
    try {
      // The kind of business first: it decides the menus the owner will see.
      const kind = await fetch("/api/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ vertical: form.vertical }),
      });
      if (!kind.ok) {
        const body = await kind.json().catch(() => ({}));
        return setError(extractFrappeError(body) ?? "The business category could not be saved. Try again.");
      }
      const res = await call("/api/setup", {
        company_name: form.name.trim(),
        fy_start_month: form.month,
        constitution: form.constitution,
        gst_registered: form.gst === "yes",
        gstin: form.gst === "yes" ? form.gstin.trim() : "",
        bank_account: form.bank.trim(),
      });
      if (res.error) return setError(res.error);
      setVersion((v) => v + 1);
    } catch {
      setError("Could not reach the server. Check the connection and try again.");
    } finally {
      setBusy(false);
    }
  }

  if (!status) return error ? <Problem>{error}</Problem> : <Loading />;

  if (status.company)
    return (
      <Finish
        status={status}
        settings={settings}
        hasAddress={hasAddress}
        onChange={() => setVersion((v) => v + 1)}
      />
    );

  if (status.running)
    return (
      <div className="flex flex-col gap-5">
        <Title>Set up your business</Title>
        <section className="ng-card p-6 flex items-center gap-4" role="status">
          <span className="w-6 h-6 shrink-0 rounded-full border-2 border-[#29352F] border-t-[#34D399] animate-spin" aria-hidden="true" />
          <div>
            <h2 className="text-[17px] font-medium">Creating your accounts</h2>
            <p className="text-sm text-[#9CAAA4]">This takes one to two minutes. Keep this page open.</p>
          </div>
        </section>
      </div>
    );

  return (
    <form onSubmit={create} className="flex flex-col gap-5">
      <div>
        <Title>Set up your business</Title>
        <p className="text-[15px] text-[#9CAAA4]">
          Enter the details exactly as on the GST certificate. The legal name, financial year and GSTIN cannot be changed here after setup.
        </p>
      </div>
      {status.error && !error && (
        <Problem>The previous setup was not completed. Check the details and try again. ({status.error})</Problem>
      )}

      <section className="ng-card p-4 flex flex-col gap-4">
        <h2 className="text-[17px] font-medium">Business</h2>
        <label>
          <span className="ng-label">Business category</span>
          <select id="vertical" className="ng-input" required value={form.vertical} onChange={(e) => set({ vertical: e.target.value })}>
            <option value="" disabled>
              Select a category
            </option>
            {VERTICALS.map((v) => (
              <option key={v}>{v}</option>
            ))}
          </select>
        </label>
        <label>
          <span className="ng-label">Legal name</span>
          <input id="company_name" className="ng-input" required autoComplete="organization" value={form.name} onChange={(e) => set({ name: e.target.value })} />
        </label>
        <div className="grid sm:grid-cols-2 gap-4">
          <label>
            <span className="ng-label">Constitution of business</span>
            <select id="constitution" className="ng-input" required value={form.constitution} onChange={(e) => set({ constitution: e.target.value })}>
              <option value="" disabled>
                Select
              </option>
              {CONSTITUTIONS.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
          </label>
          <label>
            <span className="ng-label">Financial year starts in</span>
            <select id="fy_start_month" className="ng-input" value={form.month} onChange={(e) => set({ month: Number(e.target.value) })}>
              {MONTHS.map((m, i) => (
                <option key={m} value={i + 1}>
                  {m}
                </option>
              ))}
            </select>
          </label>
        </div>
      </section>

      <section className="ng-card p-4 flex flex-col gap-4">
        <h2 className="text-[17px] font-medium">GST</h2>
        <Choices label="GST registration" items={GST} on={form.gst} onPick={(gst) => set({ gst })} />
        {form.gst === "yes" && (
          <label>
            <span className="ng-label">GSTIN</span>
            <input
              id="gstin"
              className="ng-input ng-fig"
              required
              minLength={15}
              maxLength={15}
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
              value={form.gstin}
              onChange={(e) => set({ gstin: e.target.value.toUpperCase().replace(/\s/g, "") })}
            />
          </label>
        )}
      </section>

      <section className="ng-card p-4 flex flex-col gap-4">
        <div>
          <h2 className="text-[17px] font-medium">Bank account</h2>
          <p className="text-sm text-[#9CAAA4]">The name used in your accounts for UPI, card and bank receipts. Do not enter the account number.</p>
        </div>
        <label>
          <span className="ng-label">Account name (optional)</span>
          <input id="bank_account" className="ng-input" autoComplete="off" placeholder="HDFC Current" value={form.bank} onChange={(e) => set({ bank: e.target.value })} />
        </label>
      </section>

      <Problem>{error}</Problem>
      <button type="submit" disabled={busy} className="ng-btn ng-btn-primary !min-h-[52px] !text-base">
        {busy ? "Creating…" : "Create business"}
      </button>
    </form>
  );
}

/** The books exist: what is left, for this kind of business only. */
function Finish({
  status,
  settings,
  hasAddress,
  onChange,
}: {
  status: SetupStatus;
  settings: GymSettings | null;
  hasAddress: boolean;
  onChange: () => void;
}) {
  const kind = settings?.vertical;
  const memberships = kind !== PROPS_VERTICAL && (kind !== TURF_VERTICAL || !!settings?.memberships_enabled);
  const hidden = new Set([
    "business",
    "owner_login",
    ...(kind === PROPS_VERTICAL ? ["branches", "profit_first"] : []),
    ...(memberships ? [] : ["plans", "members"]),
  ]);
  const owner = status.steps.find((s) => s.key === "owner_login");
  const links = [
    ...(kind === PROPS_VERTICAL
      ? [{ key: "invoice", href: "/business", done: hasAddress, label: "Invoice settings", hint: "Business address, logo, bank account and UPI ID shown on invoices." }]
      : []),
    ...status.steps.filter((s) => !hidden.has(s.key)).map((s) => ({ ...s, ...(STEPS[s.key] ?? { label: s.label, hint: "" }) })),
  ];
  return (
    <div className="flex flex-col gap-5">
      <Title>Finish setup</Title>
      <section className="ng-card p-4 flex items-center gap-3">
        <Tick done />
        <div className="min-w-0">
          <h2 className="text-[17px] font-medium truncate">{status.company}</h2>
          <p className="text-sm text-[#9CAAA4]">{[kind, status.constitution].filter(Boolean).join(" · ")}</p>
        </div>
      </section>

      <section className="ng-card p-4 flex flex-col gap-4">
        <div className="flex items-center gap-3">
          <Tick done={!!owner?.done} />
          <div>
            <h2 className="text-[17px] font-medium">Owner login</h2>
            <p className="text-sm text-[#9CAAA4]">
              {owner?.done ? "Created. Use it for daily work instead of the administrator login." : "The owner signs in with this email and password."}
            </p>
          </div>
        </div>
        {!owner?.done && <OwnerLogin onDone={onChange} />}
      </section>

      {links.length > 0 && (
        <div className="ng-card divide-y divide-[#29352F] overflow-hidden">
          {links.map((s) => (
            <Link key={s.key} href={s.href} className="flex items-center gap-3 px-4 py-3 min-h-[68px] hover:bg-[#E6EDEA]/[0.03]">
              <Tick done={s.done} />
              <span className="min-w-0 flex-1">
                <span className="block text-base">{s.label}</span>
                <span className="block text-sm text-[#9CAAA4]">{s.hint}</span>
              </span>
              <span aria-hidden="true" className="text-[#9CAAA4]">
                ›
              </span>
            </Link>
          ))}
        </div>
      )}

      <Link href="/dashboard" className="ng-btn ng-btn-primary !min-h-[52px] !text-base">
        Open NetGainZ
      </Link>
    </div>
  );
}

function Tick({ done }: { done?: boolean }) {
  return (
    <span
      role="img"
      aria-label={done ? "Completed" : "Pending"}
      className={`grid place-items-center w-7 h-7 shrink-0 rounded-full text-sm ${done ? "bg-[#34D399] text-[#0B100E]" : "border border-[#4A5851]"}`}
    >
      {done ? "✓" : ""}
    </span>
  );
}

function OwnerLogin({ onDone }: { onDone: () => void }) {
  const [f, setF] = useState({ full_name: "", email: "", password: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function add(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const res = await call("/api/staff", { ...f, full_name: f.full_name.trim(), email: f.email.trim(), role: "Gym Owner" });
    setBusy(false);
    if (res.error) return setError(res.error);
    onDone();
  }
  return (
    <form onSubmit={add} className="flex flex-col gap-4">
      <label>
        <span className="ng-label">Full name</span>
        <input id="owner_name" className="ng-input" required autoComplete="off" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} />
      </label>
      <label>
        <span className="ng-label">Email</span>
        <input id="owner_email" type="email" className="ng-input" required autoComplete="off" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
      </label>
      <label>
        <span className="ng-label">Password</span>
        <input id="owner_password" type="password" className="ng-input" required minLength={8} autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
        <span className="block mt-1.5 text-sm text-[#9CAAA4]">At least 8 characters. Share it with the owner privately.</span>
      </label>
      <Problem>{error}</Problem>
      <button type="submit" disabled={busy} className="ng-btn ng-btn-secondary">
        {busy ? "Creating…" : "Create owner login"}
      </button>
    </form>
  );
}
