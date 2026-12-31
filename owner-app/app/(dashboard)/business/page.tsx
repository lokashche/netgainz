"use client";

// What goes on every bill besides the sale: address, logo, contact, bank account and UPI ID.

import { useEffect, useState } from "react";
import GstSettings, { type ShortCode } from "@/app/components/GstSettings";
import NumberSettings from "@/app/components/NumberSettings";
import PhotoPick from "@/app/components/PhotoPick";
import { Loading, Problem, Title } from "@/app/components/kit";
import { call } from "@/lib/orders";

const TEXTS = ["phone", "email", "upi_id", "account_name", "account_number", "ifsc", "bank_name", "note"] as const;
type Texts = Record<(typeof TEXTS)[number], string>;
type Address = { line: string; city: string; pincode: string };
type Details = Texts & { address: Address; name: string; gstin: string | null; logo: string | null; hsn_digits: number; short_hsn: ShortCode[] };

export default function BusinessPage() {
  const [data, setData] = useState<Details | null>(null);
  const [newLogo, setNewLogo] = useState(false);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    void call<Details>("/api/business").then((res) => {
      if (!alive) return;
      if (res.data) setData(res.data);
      else setError(res.error);
    });
    return () => {
      alive = false;
    };
  }, []);

  if (!data) return error ? <Problem>{error}</Problem> : <Loading />;

  const set = (change: Partial<Details>) => {
    setData({ ...data, ...change });
    setSaved(false);
    setError(null);
  };
  const field = (key: keyof Texts, label: string, rest: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <label>
      <span className="ng-label">{label}</span>
      <input className="ng-input" autoComplete="off" {...rest} value={data[key]} onChange={(e) => set({ [key]: e.target.value })} />
    </label>
  );

  const place = (key: keyof Address, label: string, rest: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <label>
      <span className="ng-label">{label}</span>
      <input
        className="ng-input"
        autoComplete="off"
        {...rest}
        value={data.address[key]}
        onChange={(e) => set({ address: { ...data.address, [key]: e.target.value } })}
      />
    </label>
  );

  async function save() {
    if (!data) return;
    setBusy(true);
    setError(null);
    const res = await call<Details>("/api/business", {
      ...Object.fromEntries(TEXTS.map((k) => [k, data[k]])),
      address: data.address,
      ...(newLogo ? (data.logo ? { logo: data.logo } : { remove_logo: 1 }) : {}),
    });
    setBusy(false);
    if (!res.data) return setError(res.error);
    setData(res.data);
    setNewLogo(false);
    setSaved(true);
  }

  return (
    <div className="flex flex-col gap-5 max-w-2xl mx-auto w-full">
      <Title>Invoice settings</Title>
      <section className="ng-card p-4 flex flex-col gap-4">
        <div>
          <h2 className="text-[17px] font-medium text-[#E6EDEA]">{data.name}</h2>
          {data.gstin && <p className="ng-fig text-sm text-[#9CAAA4]">GSTIN {data.gstin}</p>}
        </div>
        <PhotoPick
          logo
          what="logo"
          picture={data.logo}
          onPick={(logo) => {
            setNewLogo(true);
            set({ logo });
          }}
          onRemove={() => {
            setNewLogo(true);
            set({ logo: null });
          }}
        />
        {field("phone", "Phone", { inputMode: "tel" })}
        {field("email", "Email", { type: "email" })}
        {field("note", "Invoice footer note", { placeholder: "Thank you for your business.", maxLength: 200 })}
      </section>

      <section className="ng-card p-4 flex flex-col gap-4">
        <div>
          <h2 className="text-[17px] font-medium text-[#E6EDEA]">Business address</h2>
          <p className="text-sm text-[#9CAAA4]">
            {data.gstin ? "Required on a GST invoice. Enter it as on your GST certificate." : "Shown on invoices."} Earlier invoices keep the
            address they were created with.
          </p>
        </div>
        {place("line", "Address")}
        {place("city", "City")}
        {place("pincode", "PIN code", { inputMode: "numeric", maxLength: 6, className: "ng-input ng-fig" })}
      </section>

      <section className="ng-card p-4 flex flex-col gap-4">
        <div>
          <h2 className="text-[17px] font-medium text-[#E6EDEA]">UPI</h2>
          <p className="text-sm text-[#9CAAA4]">Unpaid invoices show a UPI QR code for the balance due.</p>
        </div>
        {field("upi_id", "UPI ID", { placeholder: "name@bank", autoCapitalize: "none", spellCheck: false })}
      </section>

      <section className="ng-card p-4 flex flex-col gap-4">
        <div>
          <h2 className="text-[17px] font-medium text-[#E6EDEA]">Bank account</h2>
          <p className="text-sm text-[#9CAAA4]">Shown on invoices for bank transfers. Verify the account number before saving.</p>
        </div>
        {field("account_name", "Account holder name")}
        {field("account_number", "Account number", { inputMode: "numeric", className: "ng-input ng-fig" })}
        {field("ifsc", "IFSC code", { autoCapitalize: "characters", className: "ng-input ng-fig uppercase" })}
        {field("bank_name", "Bank and branch")}
      </section>

      <Problem>{error}</Problem>
      {saved && (
        <p role="status" className="rounded-lg bg-[#34D399]/[0.1] px-3.5 py-3 text-[15px] text-[#D1FAE5]">
          Saved.
        </p>
      )}
      <button type="button" disabled={busy} onClick={save} className="ng-btn ng-btn-primary !min-h-[52px] !text-base">
        {busy ? "Saving…" : "Save"}
      </button>

      <GstSettings digits={data.hsn_digits} short={data.short_hsn} />
      <NumberSettings />
    </div>
  );
}
