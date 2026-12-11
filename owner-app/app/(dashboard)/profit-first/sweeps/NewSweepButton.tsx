"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { extractFrappeError } from "@/lib/frappe";

export default function NewSweepButton() {
  const router = useRouter();
  const [window, setWindow] = useState("Trailing 12 Months");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function create() {
    setBusy(true);
    setError(null);
    try {
      const res = await fetch("/api/profit-first/sweeps", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ window }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok || !body?.name) {
        setError(extractFrappeError(body) ?? `Error ${res.status}`);
        setBusy(false);
        return;
      }
      router.push(`/profit-first/sweeps/${body.name}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unexpected error");
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col items-end gap-1">
      <div className="flex items-center gap-2">
        <select
          value={window}
          onChange={(e) => setWindow(e.target.value)}
          disabled={busy}
          className="text-sm bg-[#1A211E] border border-[#232D28] text-[#E6EDEA] rounded-lg px-3 py-2 focus:outline-none focus:ring-2 focus:ring-[#34D399]"
        >
          <option value="Trailing 12 Months">Trailing 12 Months</option>
          <option value="This Month">This Month</option>
        </select>
        <button
          type="button"
          onClick={create}
          disabled={busy}
          className="bg-[#34D399] text-[#0B100E] font-semibold rounded-lg py-2 px-4 text-sm hover:bg-[#6EE7B7] disabled:opacity-50 transition-colors"
        >
          {busy ? "Creating…" : "New proposal"}
        </button>
      </div>
      {error && <p className="text-[#F87171] text-xs">{error}</p>}
    </div>
  );
}
