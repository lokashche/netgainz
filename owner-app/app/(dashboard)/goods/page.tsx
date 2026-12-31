"use client";

// Stock — what can be sold right now. Goods come in through Purchases and go out
// through Sales; here the owner sets a price or corrects a count.

import { useCallback, useEffect, useState } from "react";
import NewItemSheet from "@/app/components/NewItemSheet";
import PhotoPick from "@/app/components/PhotoPick";
import Sheet from "@/app/components/Sheet";
import { Empty, List, ListRow, Loading, NumInput, Problem, SearchBox, Sum, Title } from "@/app/components/kit";
import { call, matches, photoUrl, rs, units, type Goods, type GoodsList } from "@/lib/orders";
import type { BillOptions } from "@/lib/bills";

function ItemSheet({
  item,
  owner,
  onClose,
  onDone,
  onPhoto,
}: {
  item: Goods;
  owner: boolean;
  onClose: () => void;
  onDone: () => void;
  onPhoto: () => void;
}) {
  const [photo, setPhoto] = useState(item.photo);
  const [sending, setSending] = useState(false);
  const [price, setPrice] = useState(item.sell_price ? String(item.sell_price) : "");
  const [count, setCount] = useState(String(item.on_hand));
  const [cost, setCost] = useState("");
  const [hsn, setHsn] = useState(item.gst_hsn_code ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const counted = count !== "" && Number(count) !== item.on_hand;
  const priced = Number(price) > 0 && Number(price) !== item.sell_price;
  const coded = hsn.trim() !== "" && hsn.trim() !== (item.gst_hsn_code ?? "");
  const askCost = counted && Number(count) > 0 && !item.average_cost;

  // A photo is saved as soon as it is taken.
  async function keep(data: string | null) {
    setSending(true);
    setError(null);
    const res = await call<{ photo: string | null }>("/api/goods/photo", { goods_item: item.name, photo: data });
    setSending(false);
    if (!res.data) return setError(res.error);
    setPhoto(res.data.photo);
    onPhoto();
  }

  async function save() {
    setBusy(true);
    setError(null);
    let failed: string | undefined;
    if (coded) {
      const res = await call("/api/goods/hsn", { goods_items: item.name, gst_hsn_code: hsn });
      failed = res.error;
    }
    if (!failed && counted) {
      const res = await call("/api/parties/count", {
        goods_item: item.name,
        count: Number(count),
        unit_cost: Number(cost) || null,
      });
      failed = res.error;
    }
    if (!failed && priced) {
      const res = await call("/api/goods/price", { goods_item: item.name, sell_price: Number(price) });
      failed = res.error;
    }
    setBusy(false);
    if (failed) setError(failed);
    else onDone();
  }

  return (
    <Sheet
      open
      title={item.goods_name}
      onClose={onClose}
      error={error}
      footer={
        owner && (
          <button
            type="button"
            disabled={busy || (!counted && !priced && !coded)}
            onClick={save}
            className="ng-btn ng-btn-primary w-full !min-h-[52px] !text-base"
          >
            {busy ? "Saving…" : "Save"}
          </button>
        )
      }
    >
      <div className="flex flex-col gap-5">
        {photo && (
          // eslint-disable-next-line @next/next/no-img-element -- already small, and private to this login
          <img src={photoUrl(item.name, photo)} alt={item.goods_name} className="w-full h-52 object-contain rounded-xl bg-[#0B100E]" />
        )}
        {owner && (
          <PhotoPick picture={photoUrl(item.name, photo)} busy={sending} onPick={(d) => void keep(d)} onRemove={() => void keep(null)} />
        )}
        <dl className="flex flex-col gap-2.5">
          <Sum label="In stock" value={units(item.on_hand, item.unit)} />
          {item.promised > 0 && <Sum label="Reserved for orders" value={units(item.promised, item.unit)} />}
          <Sum label="Available" value={units(item.free, item.unit)} strong />
          {!!item.average_cost && <Sum label="Average cost price" value={rs(item.average_cost)} />}
          {!owner && <Sum label="Selling price, before GST" value={rs(item.sell_price)} />}
        </dl>
        {owner && (
          <div className="grid grid-cols-2 gap-3">
            <label>
              <span className="ng-label">Selling price, before GST</span>
              <NumInput
                value={price}
                onChange={(v) => {
                  setPrice(v);
                  setError(null);
                }}
              />
            </label>
            <label>
              <span className="ng-label">Physical stock count</span>
              <NumInput
                value={count}
                onChange={(v) => {
                  setCount(v);
                  setError(null);
                }}
              />
            </label>
            {askCost && (
              <label className="col-span-2">
                <span className="ng-label">Cost price per unit</span>
                <NumInput value={cost} onChange={setCost} />
              </label>
            )}
            <label>
              <span className="ng-label">HSN/SAC code</span>
              <input
                className="ng-input ng-fig"
                inputMode="numeric"
                autoComplete="off"
                value={hsn}
                onChange={(e) => {
                  setHsn(e.target.value);
                  setError(null);
                }}
              />
            </label>
          </div>
        )}
      </div>
    </Sheet>
  );
}

export default function StockPage() {
  const [list, setList] = useState<GoodsList | null>(null);
  const [options, setOptions] = useState<BillOptions | null>(null);
  const [find, setFind] = useState("");
  const [open, setOpen] = useState<Goods | "new" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [res, opts] = await Promise.all([call<GoodsList>("/api/goods"), call<BillOptions>("/api/bills/options")]);
    if (!res.data) return setError(res.error);
    setError(null);
    setList({ ...res.data, goods: res.data.goods.filter((g) => g.track_stock) });
    if (opts.data) setOptions(opts.data);
  }, []);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- first load
    void load();
  }, [load]);

  const close = useCallback(() => setOpen(null), []);
  const done = useCallback(() => {
    setOpen(null);
    void load();
  }, [load]);
  const shown = (list?.goods ?? []).filter((g) => !find.trim() || matches(g.goods_name, find.trim()));
  const add = list?.is_owner && options && (
    <button type="button" className="ng-btn ng-btn-primary shrink-0" onClick={() => setOpen("new")}>
      + Add item
    </button>
  );

  return (
    <div className="flex flex-col gap-4 max-w-3xl mx-auto w-full">
      <Title action={!!list?.goods.length && add}>Stock</Title>
      <Problem>{error}</Problem>
      {!list && !error && <Loading />}
      {list && list.goods.length === 0 && (
        <Empty title="No items in stock" action={add}>
          Add your opening stock here, or enter a bill in Purchases.
        </Empty>
      )}
      {list && list.goods.length > 0 && (
        <>
          {list.stock_value !== undefined && (
            <div className="ng-card p-4 flex items-baseline justify-between gap-3">
              <span className="text-[15px] text-[#9CAAA4]">Stock value (at cost)</span>
              <span className="ng-fig text-[22px] text-[#E6EDEA]">{rs(list.stock_value)}</span>
            </div>
          )}
          <SearchBox value={find} onChange={setFind} label="Item name or code" />
          <List>
            {shown.map((g) => (
              <ListRow
                key={g.name}
                onClick={() => setOpen(g)}
                mark={g.goods_name}
                photo={photoUrl(g.name, g.photo)}
                big
                title={g.goods_name}
                sub={g.sell_price ? rs(g.sell_price) : "Price not set"}
                right={units(g.free, g.unit)}
                under={g.promised > 0 ? `${g.promised} reserved` : g.free > 0 ? "Available" : "Out of stock"}
                tone={g.free <= 0 ? "late" : g.promised > 0 ? "due" : "muted"}
              />
            ))}
          </List>
          {!shown.length && <p className="px-1 text-[15px] text-[#9CAAA4]">No matching items.</p>}
        </>
      )}
      {open === "new" && options && (
        <NewItemSheet rates={options.gst_rates} usualRate={options.new_item.gst_rate} usualHsn={options.new_item.gst_hsn_code} counted onClose={close} onDone={done} />
      )}
      {open && open !== "new" && <ItemSheet item={open} owner={!!list?.is_owner} onClose={close} onDone={done} onPhoto={load} />}
    </div>
  );
}
