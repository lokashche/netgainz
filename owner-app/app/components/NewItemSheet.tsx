"use client";

import { useState } from "react";
import PhotoPick from "@/app/components/PhotoPick";
import Sheet from "@/app/components/Sheet";
import { Choices, NumInput } from "@/app/components/kit";
import { call, type Goods } from "@/lib/orders";

type Item = Pick<Goods, "name" | "goods_name" | "sell_price" | "gst_rate">;

/** Something sold that is not in the list yet: goods already on the shelf when
 *  ``counted``, otherwise setup work, transport or a one-off piece. */
export default function NewItemSheet({
  rates,
  usualRate,
  usualHsn = "",
  counted = false,
  onClose,
  onDone,
}: {
  rates: number[];
  usualRate: number;
  usualHsn?: string;
  counted?: boolean;
  onClose: () => void;
  onDone: (item: Item) => void;
}) {
  const [name, setName] = useState("");
  const [price, setPrice] = useState("");
  const [rate, setRate] = useState(rates.includes(usualRate) ? usualRate : (rates[0] ?? 0));
  const [hsn, setHsn] = useState(usualHsn);
  const [count, setCount] = useState("");
  const [cost, setCost] = useState("");
  const [unit, setUnit] = useState<"Nos" | "Set">("Nos");
  const [photo, setPhoto] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    if (!name.trim()) return setError("What is it called?");
    if (!(Number(price) > 0)) return setError("What does one cost the customer?");
    if (counted && Number(count) > 0 && !(Number(cost) > 0)) return setError("What did one cost you?");
    setBusy(true);
    setError(null);
    const res = await call<{ name: string }>("/api/goods", {
      goods_name: name.trim(),
      sell_price: Number(price),
      gst_rate: rate,
      gst_hsn_code: hsn,
      photo,
      ...(counted ? { track_stock: 1, unit, count: Number(count) || 0, unit_cost: Number(cost) || 0 } : { track_stock: 0 }),
    });
    setBusy(false);
    if (!res.data) return setError(res.error);
    onDone({ name: res.data.name, goods_name: name.trim(), sell_price: Number(price), gst_rate: rate });
  }

  return (
    <Sheet
      open
      title={counted ? "Add an item" : "Something else"}
      subtitle={counted ? "Goods already on your shelves." : "Work, transport, or an item you don't count in stock."}
      onClose={onClose}
      error={error}
      footer={
        <button
          type="button"
          disabled={busy}
          onClick={save}
          className="ng-btn ng-btn-primary w-full !min-h-[48px] text-[15px]"
        >
          {busy ? "Saving…" : (counted ? "Add to stock" : "Add to the bill")}
        </button>
      }
    >
      <div className="flex flex-col gap-4" onChange={() => setError(null)}>
        <label>
          <span className="ng-label">What it is</span>
          <input
            className="ng-input"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder={counted ? "Name or code" : "Stage setup"}
            autoComplete="off"
          />
        </label>
        {counted && <PhotoPick picture={photo} onPick={setPhoto} onRemove={() => setPhoto(null)} />}
        <div className="grid grid-cols-2 gap-3">
          <label>
            <span className="ng-label">Price, before GST</span>
            <NumInput value={price} onChange={setPrice} />
          </label>
          <label>
            <span className="ng-label">HSN or SAC code</span>
            <input
              className="ng-input ng-fig"
              inputMode="numeric"
              value={hsn}
              onChange={(e) => setHsn(e.target.value)}
              autoComplete="off"
            />
          </label>
        </div>
        {counted && (
          <>
            <div className="grid grid-cols-2 gap-3">
              <label>
                <span className="ng-label">How many you have</span>
                <NumInput value={count} onChange={setCount} />
              </label>
              <label>
                <span className="ng-label">One cost you</span>
                <NumInput value={cost} onChange={setCost} />
              </label>
            </div>
            <Choices
              label="Counted in"
              items={[
                { key: "Nos", label: "Pieces" },
                { key: "Set", label: "Sets" },
              ]}
              on={unit}
              onPick={setUnit}
            />
          </>
        )}
        <div>
          <span className="ng-label">GST</span>
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="GST rate">
            {rates.map((r) => (
              <button
                key={r}
                type="button"
                aria-pressed={rate === r}
                onClick={() => setRate(r)}
                className={`px-4 min-h-[44px] rounded-lg text-[15px] border transition-colors ${
                  rate === r
                    ? "border-[#34D399] text-[#34D399] bg-[#34D399]/[0.08]"
                    : "border-[#4A5851] text-[#C9D5CF] hover:text-[#E6EDEA]"
                }`}
              >
                {r}%
              </button>
            ))}
          </div>
        </div>
      </div>
    </Sheet>
  );
}
