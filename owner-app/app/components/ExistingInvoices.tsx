"use client";

// Asks whether invoices already made should show the logo and contact details as they are
// now. They keep the ones they were made with unless the owner says so.

import Sheet from "@/app/components/Sheet";

const listed = (words: string[]) => (words.length > 1 ? `${words.slice(0, -1).join(", ")} and ${words.at(-1)}` : words[0]);

export default function ExistingInvoices({
  changed,
  count,
  busy,
  onClose,
  onPick,
}: {
  /** What is about to change; empty when only the existing invoices are to be updated. */
  changed: string[];
  count: number;
  busy: boolean;
  onClose: () => void;
  onPick: (update: boolean) => void;
}) {
  const them = `${count} ${count === 1 ? "invoice or estimate" : "invoices and estimates"}`;
  const big = "w-full !min-h-[52px] !text-base";
  return (
    <Sheet
      open
      title={changed.length ? "Keep existing invoices as they are?" : "Update existing invoices?"}
      onClose={onClose}
      footer={
        <div className="flex flex-col gap-2">
          <button type="button" disabled={busy} onClick={() => (changed.length ? onPick(false) : onClose())} className={`ng-btn ng-btn-primary ${big}`}>
            {busy ? "Saving…" : "Keep existing invoices as they are"}
          </button>
          <button type="button" disabled={busy} onClick={() => onPick(true)} className={`ng-btn ng-btn-secondary ${big}`}>
            Update existing invoices
          </button>
        </div>
      }
    >
      <p className="text-[15px] text-[#C9D5CF]">
        {changed.length
          ? `New invoices will show the new ${listed(changed)}. You already have ${them}. They keep the earlier ${listed(changed)} unless you update them.`
          : `${them} will show the current logo, phone, email and footer note when opened or printed.`}
      </p>
      <p className="mt-3 text-[15px] text-[#C9D5CF]">
        Updating changes only how they look, not the amounts or the accounts. It cannot be undone, and copies already sent to customers do not change.
      </p>
    </Sheet>
  );
}
