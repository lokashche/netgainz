"use client";

import { useState, useEffect, SyntheticEvent } from "react";
import { useRouter, useParams } from "next/navigation";
import type { ExpenseCategory, GymExpense, ExpenseFrequency } from "@/lib/types";
import { extractFrappeError } from "@/lib/frappe";
import { useRole } from "@/lib/role";
import LinkFieldPicker, { type LinkFieldOption } from "@/app/components/LinkFieldPicker";
import PayModes from "@/app/components/PayModes";

async function fetchCategories(q: string): Promise<LinkFieldOption[]> {
  const url = q
    ? `/api/expense-categories?q=${encodeURIComponent(q)}`
    : "/api/expense-categories";
  const res = await fetch(url);
  if (!res.ok) return [];
  const body = (await res.json()) as { data?: ExpenseCategory[] };
  return (body.data ?? []).map((c) => ({
    id: c.name,
    label: c.category_name,
    sub: c.description || undefined,
  }));
}

const inputClass =
  "w-full px-3 py-2.5 rounded-lg text-sm focus:outline-none focus:ring-2 focus:border-transparent bg-[#1A211E] border border-[#232D28] text-[#E6EDEA] placeholder:text-[#8A9791] focus:ring-[#34D399] appearance-none";

const labelClass = "block text-xs uppercase tracking-wider mb-1 text-[#8A9791]";

const FREQUENCIES: ExpenseFrequency[] = ["Monthly", "Quarterly", "Annually"];

function formatAmount(amount?: number): string {
  if (amount === undefined || amount === null) return "—";
  return Number(amount).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

export default function ExpenseDetailPage() {
  const router = useRouter();
  const params = useParams<{ id: string }>();
  const id = params.id;
  const { owner } = useRole();

  const [expense, setExpense] = useState<GymExpense | null>(null);
  const [date, setDate] = useState("");
  const [category, setCategory] = useState("");
  const [amount, setAmount] = useState("");
  const [vendor, setVendor] = useState("");
  const [mode, setMode] = useState<string | null>(null);
  const [is_recurring, setIsRecurring] = useState(false);
  const [frequency, setFrequency] = useState<ExpenseFrequency>("Monthly");
  const [notes, setNotes] = useState("");

  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  function populateForm(exp: GymExpense) {
    setExpense(exp);
    setDate(exp.date ?? "");
    setCategory(exp.category ?? "");
    setAmount(exp.amount !== undefined ? String(exp.amount) : "");
    setVendor(exp.vendor ?? "");
    setMode(exp.payment_mode ?? null);
    setIsRecurring(exp.is_recurring === 1);
    setFrequency((exp.frequency as ExpenseFrequency) || "Monthly");
    setNotes(exp.notes ?? "");
  }

  useEffect(() => {
    async function load() {
      try {
        const res = await fetch(`/api/expenses/${encodeURIComponent(id)}`);
        if (!res.ok) {
          setError("The expense could not be loaded. Try again.");
          setLoading(false);
          return;
        }
        const body = await res.json() as { data?: GymExpense };
        const exp = body.data;
        if (!exp) {
          setError("Expense not found.");
          setLoading(false);
          return;
        }
        populateForm(exp);
      } catch {
        setError("The request could not be completed. Try again.");
      } finally {
        setLoading(false);
      }
    }
    load();
  }, [id]);

  async function handleSubmit(e: SyntheticEvent<HTMLFormElement>) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setSuccess(null);

    const payload: Record<string, string | number> = {
      date,
      category,
      amount: parseFloat(amount),
      is_recurring: is_recurring ? 1 : 0,
    };
    if (mode) payload.payment_mode = mode;
    if (vendor) payload.vendor = vendor;
    if (is_recurring) payload.frequency = frequency;
    if (notes) payload.notes = notes;

    try {
      const res = await fetch(`/api/expenses/${encodeURIComponent(id)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        setError(extractFrappeError(body) ?? "The expense could not be updated.");
        setSubmitting(false);
        return;
      }

      const body = await res.json() as { data?: GymExpense };
      if (body.data) populateForm(body.data);
      setSuccess("Expense updated.");
    } catch {
      setError("The request could not be completed. Try again.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDelete() {
    if (!confirm(`Delete expense ${id}? This cannot be undone.`)) return;
    setDeleting(true);
    setError(null);

    try {
      const res = await fetch(`/api/expenses/${encodeURIComponent(id)}`, {
        method: "DELETE",
      });

      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        setError(extractFrappeError(body) ?? "The expense could not be deleted.");
        setDeleting(false);
        return;
      }

      router.push("/expenses");
    } catch {
      setError("The request could not be completed. Try again.");
      setDeleting(false);
    }
  }

  if (loading) {
    return (
      <div className="max-w-2xl">
        <p className="text-[#8A9791] text-sm">Loading…</p>
      </div>
    );
  }

  return (
    <div className="max-w-2xl">
      <div className="flex items-center gap-4 mb-6">
        <a href="/expenses" className="text-sm text-[#8A9791] hover:text-[#34D399] transition-colors">
          ← Expenses
        </a>
        <h1 className="text-2xl font-bold text-[#E6EDEA]">{owner ? "Edit expense" : "Expense"}</h1>
      </div>

      {/* Read-only info row */}
      {expense && (
        <div className="bg-[#131A17] border border-[#232D28] rounded-xl p-4 mb-6 flex flex-wrap items-center gap-4">
          <span className="font-mono text-[#6EE7B7] text-sm">{expense.name}</span>
          <span className="text-[#34D399] text-2xl font-bold">
            ₹{formatAmount(expense.amount)}
          </span>
          {expense.is_recurring === 1 ? (
            <span className="bg-[rgba(110,231,183,0.15)] text-[#6EE7B7] text-xs font-medium px-2.5 py-0.5 rounded-full">
              Recurring
            </span>
          ) : (
            <span className="bg-[rgba(138,151,145,0.15)] text-[#8A9791] text-xs font-medium px-2.5 py-0.5 rounded-full">
              One-time
            </span>
          )}
        </div>
      )}

      <form onSubmit={handleSubmit} className="bg-[#131A17] rounded-xl border border-[#232D28] p-6 sm:p-8">
       <fieldset disabled={!owner} className="space-y-5">
        {error && (
          <div className="bg-[rgba(248,113,113,0.1)] border border-[#F87171] text-[#F87171] rounded-lg p-3 text-sm">
            {error}
          </div>
        )}
        {success && (
          <div className="bg-[rgba(52,211,153,0.1)] border border-[#34D399] text-[#34D399] rounded-lg p-3 text-sm">
            {success}
          </div>
        )}

        {/* Date + Category */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className={labelClass}>Date</label>
            <input
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
              className={inputClass}
            />
          </div>
          <div>
            <label className={labelClass}>Category</label>
            <LinkFieldPicker
              value={category}
              onChange={(id) => setCategory(id)}
              fetchOptions={fetchCategories}
              placeholder="Search categories…"
              emptyHint="No categories found"
              inputClassName={inputClass}
            />
          </div>
        </div>

        {/* Amount + Vendor */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className={labelClass}>Amount</label>
            <input
              type="number"
              step="0.01"
              min="0"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              placeholder="0.00"
              className={inputClass}
            />
          </div>
          <div>
            <label className={labelClass}>Supplier or payee</label>
            <input
              type="text"
              value={vendor}
              onChange={(e) => setVendor(e.target.value)}
              placeholder="e.g. Electricity board, landlord"
              className={inputClass}
            />
          </div>
        </div>

        <PayModes
          mode={mode}
          onChange={(m) => {
            setMode(m);
            setError(null);
          }}
        />

        {/* Recurring checkbox */}
        <div className="flex items-center gap-3">
          <input
            type="checkbox"
            id="is_recurring"
            checked={is_recurring}
            onChange={(e) => setIsRecurring(e.target.checked)}
            className="w-4 h-4 rounded accent-[#34D399] cursor-pointer"
          />
          <label htmlFor="is_recurring" className="text-sm text-[#E6EDEA] cursor-pointer">
            Recurring expense
          </label>
        </div>

        {/* Frequency — only when recurring */}
        {is_recurring && (
          <div>
            <label className={labelClass}>Frequency</label>
            <select
              value={frequency}
              onChange={(e) => setFrequency(e.target.value as ExpenseFrequency)}
              className={inputClass}
            >
              {FREQUENCIES.map((f) => (
                <option key={f} value={f}>{f}</option>
              ))}
            </select>
          </div>
        )}

        {/* Notes */}
        <div>
          <label className={labelClass}>Notes</label>
          <textarea
            rows={4}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Any additional details"
            className={`${inputClass} resize-none`}
          />
        </div>

        {/* Actions */}
        <div className={owner ? "flex flex-wrap gap-3 pt-2" : "hidden"}>
          <button
            type="submit"
            disabled={submitting || deleting}
            className="bg-[#34D399] text-[#0B100E] font-semibold rounded-lg py-2.5 px-6 text-sm hover:bg-[#6EE7B7] disabled:opacity-50 transition-colors"
          >
            {submitting ? "Saving…" : "Save changes"}
          </button>
          <button
            type="button"
            onClick={handleDelete}
            disabled={submitting || deleting}
            className="border border-[#F87171] text-[#F87171] rounded-lg py-2 px-4 hover:bg-[rgba(248,113,113,0.1)] text-sm transition-colors disabled:opacity-50"
          >
            {deleting ? "Deleting…" : "Delete expense"}
          </button>
          <a
            href="/expenses"
            className="px-6 py-2.5 text-sm text-[#8A9791] hover:text-[#E6EDEA] transition-colors"
          >
            Cancel
          </a>
        </div>
       </fieldset>
      </form>
    </div>
  );
}
