"use client";

// What goes on every bill besides the sale: address, logo, contact, bank account and UPI ID.

import { useCallback, useEffect, useState } from "react";
import ExistingInvoices from "@/app/components/ExistingInvoices";
import GstSettings, { type ShortCode } from "@/app/components/GstSettings";
import NumberSettings from "@/app/components/NumberSettings";
import PhotoPick from "@/app/components/PhotoPick";
import { Loading, Problem, Title } from "@/app/components/kit";
import { call } from "@/lib/orders";

const TEXTS = ["phone", "email", "upi_id", "account_name", "account_number", "ifsc", "bank_name", "note"] as const;
type Texts = Record<(typeof TEXTS)[number], string>;
type Address = { line: string; city: string; pincode: string };
type Details = Texts & {
  address: Address;
  name: string;
  gstin: string | null;
  logo: string | null;
  hsn_digits: number;
  short_hsn: ShortCode[];
  /** Invoices and estimates there are, and those that show earlier details. */
  made: number;
  earlier: number;
};

const same = (a: string, b: string) => a.trim() === b.trim();

export default function BusinessPage() {
  const [data, setData] = useState<Details | null>(null);
  const [was, setWas] = useState<Details | null>(null);
  const [newLogo, setNewLogo] = useState(false);
  const [asking, setAsking] = useState(false);
  const close = useCallback(() => setAsking(false), []);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    void call<Details>("/api/business").then((res) => {
      if (!alive) return;
      if (res.data) {
        setData(res.data);
        setWas(res.data);
      } else setError(res.error);
    });
    return () => {
      alive = false;
    };
  }, []);

  if (!data || !was) return error ? <Problem>{error}</Problem> : <Loading />;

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

  // What an existing invoice shows of these. Where to pay is always the current one.
  const changed = [
    newLogo && "logo",
    !same(data.phone, was.phone) && "phone",
    !same(data.email, was.email) && "email",
    !same(data.note, was.note) && "footer note",
  ].filter((what): what is string => !!what);
  const edited =
    newLogo ||
    TEXTS.some((key) => !same(data[key], was[key])) ||
    (["line", "city", "pincode"] as const).some((key) => !same(data.address[key], was.address[key]));

  async function save(updateExisting: boolean) {
    if (!data) return;
    setBusy(true);
    setError(null);
    const res = await call<Details>("/api/business", {
      ...Object.fromEntries(TEXTS.map((k) => [k, data[k]])),
      address: data.address,
      ...(newLogo ? (data.logo ? { logo: data.logo } : { remove_logo: 1 }) : {}),
      update_existing: updateExisting ? 1 : 0,
    });
    setBusy(false);
    setAsking(false);
    if (!res.data) return setError(res.error);
    setData(res.data);
    setWas(res.data);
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
        {data.earlier > 0 && !edited && (
          <div className="flex flex-col gap-2 border-t border-[#29352F] pt-4">
            <p className="text-sm text-[#9CAAA4]">
              {data.earlier} existing {data.earlier === 1 ? "invoice or estimate keeps" : "invoices and estimates keep"} the logo, phone, email and
              footer note from when {data.earlier === 1 ? "it was" : "they were"} made.
            </p>
            <button type="button" onClick={() => setAsking(true)} className="ng-btn ng-btn-secondary !min-h-[48px]">
              Use the current details on them
            </button>
          </div>
        )}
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
          <p className="text-sm text-[#9CAAA4]">
            Unpaid invoices show a UPI QR code for the balance due. It always uses the current UPI ID, on earlier invoices too.
          </p>
        </div>
        {field("upi_id", "UPI ID", { placeholder: "name@bank", autoCapitalize: "none", spellCheck: false })}
      </section>

      <section className="ng-card p-4 flex flex-col gap-4">
        <div>
          <h2 className="text-[17px] font-medium text-[#E6EDEA]">Bank account</h2>
          <p className="text-sm text-[#9CAAA4]">Shown on unpaid invoices, including earlier ones. Verify the account number before saving.</p>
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
      <button type="button" disabled={busy} onClick={() => (changed.length && was.made ? setAsking(true) : void save(false))} className="ng-btn ng-btn-primary !min-h-[52px] !text-base">
        {busy ? "Saving…" : "Save"}
      </button>

      {asking && <ExistingInvoices changed={changed} count={changed.length ? was.made : was.earlier} busy={busy} onClose={close} onPick={save} />}

      <GstSettings digits={data.hsn_digits} short={data.short_hsn} />
      <NumberSettings />
    </div>
  );
}
