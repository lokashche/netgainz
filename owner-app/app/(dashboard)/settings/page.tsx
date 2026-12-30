"use client";

import { PROPS_VERTICAL } from "@/lib/nav";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, useEffect, SyntheticEvent } from "react";
import { extractFrappeError } from "@/lib/frappe";
import DeviceSetup from "@/app/components/DeviceSetup";
import type {
  AccountingMethod,
  CancellationRefundPolicy,
  CommissionPercentageBasis,
  GymSettings,
} from "@/lib/types";

const inputClass =
  "w-full px-3 py-2.5 rounded-lg text-sm focus:outline-none focus:ring-2 focus:border-transparent bg-[#1A211E] border border-[#232D28] text-[#E6EDEA] placeholder:text-[#8A9791] focus:ring-[#34D399] appearance-none";

const labelClass = "block text-xs uppercase tracking-wider mb-1 text-[#8A9791]";

// Must match the options of Business Settings.vertical on the backend.
const VERTICALS = [
  "Gym",
  "Yoga Studio",
  "Pilates Studio",
  "CrossFit Box",
  "Martial Arts",
  "Dance School",
  "Music School",
  "Sports Academy",
  "Sports Turf",
  PROPS_VERTICAL,
  "Coaching Centre",
  "Other",
];

export default function SettingsPage() {
  const router = useRouter();
  const [accounting_method, setAccountingMethod] = useState<AccountingMethod>("Cash");
  const [member_id_prefix, setMemberIdPrefix] = useState("MEM-");
  const [originalMethod, setOriginalMethod] = useState<AccountingMethod>("Cash");

  const [commission_percentage_basis, setCommissionBasis] =
    useState<CommissionPercentageBasis>("Assigned Member Revenue");
  const [commission_post_to_ledger, setCommissionPost] = useState(false);
  const [pf_per_branch, setPfPerBranch] = useState(false);
  const [renewal_reminder_days, setRenewalDays] = useState("7");
  // DS-5: what the front desk may give away without the owner, and the PIN that lets
  // the owner approve more at the desk. The PIN is write-only — it is never sent back.
  const [max_discount_percent, setMaxDiscount] = useState("10");
  const [complimentary_requires_owner, setCompOwnerOnly] = useState(true);
  const [owner_approval_pin, setOwnerPin] = useState("");
  const [renewal_reminders_enabled, setRenewalEnabled] = useState(true);

  // What kind of business this is. It picks the menu: a turf's daily screen is
  // Bookings, a gym's is Check-in. A gym that also rents a court switches bookings on.
  const [vertical, setVertical] = useState("Gym");
  const [facility_bookings_enabled, setBookingsEnabled] = useState(false);
  const [facility_term_singular, setFacilitySingular] = useState("Turf");
  const [facility_term_plural, setFacilityPlural] = useState("Turfs");
  // A turf quotes the price the customer pays; the GST is inside it, not on top.
  const [booking_prices_include_tax, setBookingTaxInside] = useState(true);
  const [shop_enabled, setShopEnabled] = useState(false);
  // Only asked of a turf: a gym always has memberships.
  const [memberships_enabled, setMembershipsEnabled] = useState(false);

  const [class_term_singular, setClassSingular] = useState("Class");
  const [class_term_plural, setClassPlural] = useState("Classes");
  const [class_auto_generate, setClassAuto] = useState(true);
  const [class_schedule_horizon_days, setClassHorizon] = useState("14");

  // OP-1: the absence window behind the Churn Risk list and its daily alert.
  const [absence_alert_days, setAbsenceDays] = useState("14");
  const [absence_alerts_enabled, setAbsenceEnabled] = useState(true);

  // OP-2: the daily in-app reminder for enquiry follow-ups.
  const [followup_reminders_enabled, setFollowupEnabled] = useState(true);

  // OP-3: each gym decides what a mid-cycle cancellation gives back.
  const [cancellation_refund_policy, setRefundPolicy] =
    useState<CancellationRefundPolicy>("No refund");

  // OP-4: pack alerts + the day-pass quick-sale prefill.
  const [pack_expiry_alert_days, setPackAlertDays] = useState("7");
  const [pack_alerts_enabled, setPackAlertsEnabled] = useState(true);
  const [day_pass_price, setDayPassPrice] = useState("");
  const [assessment_interval_days, setAssessmentInterval] = useState("90");
  const [assessment_due_soon_days, setAssessmentDueWindow] = useState("7");
  const [assessment_reminders_enabled, setAssessmentRemindersEnabled] = useState(true);
  // Money owed: how far ahead a payment counts as coming up, and the daily nudge.
  const [dues_reminder_days, setDuesReminderDays] = useState("3");
  const [dues_reminders_enabled, setDuesRemindersEnabled] = useState(true);
  const [recurring_expenses_enabled, setRecurringExpensesEnabled] = useState(true);

  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    async function load() {
      try {
        const res = await fetch("/api/settings");
        if (!res.ok) {
          setError(`Failed to load settings (${res.status})`);
          return;
        }
        const body = (await res.json()) as { data?: GymSettings };
        const s = body.data;
        if (s) {
          setAccountingMethod(s.accounting_method);
          setOriginalMethod(s.accounting_method);
          setMemberIdPrefix(s.member_id_prefix);
          if (s.commission_percentage_basis)
            setCommissionBasis(s.commission_percentage_basis);
          setCommissionPost(s.commission_post_to_ledger === 1);
          setPfPerBranch(s.pf_per_branch === 1);
          // NOT ?? — an unset Int comes back as 0, and a 0 here fails the field's own
          // "at least 1" check, which silently blocks the whole form from saving.
          setRenewalDays(String(s.renewal_reminder_days || 7));
          setMaxDiscount(String(s.max_discount_percent ?? 10));
          setCompOwnerOnly((s.complimentary_requires_owner ?? 1) === 1);
          setRenewalEnabled(s.renewal_reminders_enabled !== 0);
          setVertical(s.vertical || "Gym");
          setBookingsEnabled(s.facility_bookings_enabled === 1);
          setFacilitySingular(s.facility_term_singular || "Turf");
          setFacilityPlural(s.facility_term_plural || "Turfs");
          setBookingTaxInside(s.booking_prices_include_tax !== 0);
          setShopEnabled(s.shop_enabled === 1);
          setMembershipsEnabled(s.memberships_enabled === 1);
          // The backend field is session_term_* (renamed in v0.7).
          setClassSingular(s.session_term_singular || "Class");
          setClassPlural(s.session_term_plural || "Classes");
          setClassAuto(s.class_auto_generate !== 0);
          setClassHorizon(String(s.class_schedule_horizon_days || 14));
          setAbsenceDays(String(s.absence_alert_days || 14));
          setAbsenceEnabled(s.absence_alerts_enabled !== 0);
          setFollowupEnabled(s.followup_reminders_enabled !== 0);
          setRefundPolicy(s.cancellation_refund_policy || "No refund");
          setPackAlertDays(String(s.pack_expiry_alert_days || 7));
          setPackAlertsEnabled(s.pack_alerts_enabled !== 0);
          setDayPassPrice(s.day_pass_price ? String(s.day_pass_price) : "");
          // NOT ?? — an unset Business Settings Int serialises as 0, not null,
          // so ?? would leave the field showing "0 days".
          setAssessmentInterval(String(s.assessment_interval_days || 90));
          setAssessmentDueWindow(String(s.assessment_due_soon_days || 7));
          setAssessmentRemindersEnabled(s.assessment_reminders_enabled !== 0);
          setDuesReminderDays(String(s.dues_reminder_days || 3));
          setDuesRemindersEnabled(s.dues_reminders_enabled !== 0);
          setRecurringExpensesEnabled(s.recurring_expenses_enabled !== 0);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Unexpected error");
      } finally {
        setLoading(false);
      }
    }
    load();
  }, []);

  async function handleSubmit(e: SyntheticEvent<HTMLFormElement>) {
    e.preventDefault();

    if (accounting_method !== originalMethod) {
      const ok = confirm(
        `Changing the accounting method from ${originalMethod} to ${accounting_method} will retroactively change how all past income is calculated on the dashboard and reports. Continue?`
      );
      if (!ok) return;
    }

    setSubmitting(true);
    setError(null);
    setSuccess(null);

    try {
      const res = await fetch("/api/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          accounting_method,
          member_id_prefix,
          commission_percentage_basis,
          commission_post_to_ledger: commission_post_to_ledger ? 1 : 0,
          pf_per_branch: pf_per_branch ? 1 : 0,
          max_discount_percent: Number(max_discount_percent) || 0,
          complimentary_requires_owner: complimentary_requires_owner ? 1 : 0,
          ...(owner_approval_pin ? { owner_approval_pin } : {}),
          renewal_reminder_days: Number(renewal_reminder_days) || 7,
          renewal_reminders_enabled: renewal_reminders_enabled ? 1 : 0,
          vertical,
          facility_bookings_enabled: facility_bookings_enabled ? 1 : 0,
          facility_term_singular: facility_term_singular.trim() || "Turf",
          facility_term_plural: facility_term_plural.trim() || "Turfs",
          booking_prices_include_tax: booking_prices_include_tax ? 1 : 0,
          shop_enabled: shop_enabled ? 1 : 0,
          memberships_enabled: memberships_enabled ? 1 : 0,
          session_term_singular: class_term_singular.trim() || "Class",
          session_term_plural: class_term_plural.trim() || "Classes",
          class_auto_generate: class_auto_generate ? 1 : 0,
          class_schedule_horizon_days: Number(class_schedule_horizon_days) || 14,
          absence_alert_days: Number(absence_alert_days) || 14,
          absence_alerts_enabled: absence_alerts_enabled ? 1 : 0,
          followup_reminders_enabled: followup_reminders_enabled ? 1 : 0,
          cancellation_refund_policy,
          pack_expiry_alert_days: Number(pack_expiry_alert_days) || 7,
          pack_alerts_enabled: pack_alerts_enabled ? 1 : 0,
          day_pass_price: Number(day_pass_price) || 0,
          assessment_interval_days: Number(assessment_interval_days) || 90,
          assessment_due_soon_days: Number(assessment_due_soon_days) || 7,
          assessment_reminders_enabled: assessment_reminders_enabled ? 1 : 0,
          dues_reminder_days: Number(dues_reminder_days) || 3,
          dues_reminders_enabled: dues_reminders_enabled ? 1 : 0,
          recurring_expenses_enabled: recurring_expenses_enabled ? 1 : 0,
        }),
      });

      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        setError(extractFrappeError(body) ?? `Error ${res.status}`);
        return;
      }

      setOriginalMethod(accounting_method);
      setSuccess("Settings saved.");
      setTimeout(() => setSuccess(null), 3000);
      // The menu is built from these settings on the server; refresh it.
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unexpected error");
    } finally {
      setSubmitting(false);
    }
  }

  // The settings for members, classes, check-in and the rest are only shown to a
  // business that has memberships — a turf owner is not asked about coach commissions.
  const showMembership =
    vertical !== PROPS_VERTICAL && (vertical !== "Sports Turf" || memberships_enabled);

  if (loading) {
    return (
      <div className="flex items-center justify-center py-24 text-[#8A9791] text-sm">
        Loading…
      </div>
    );
  }

  return (
    <div className="max-w-2xl">
      <div className="flex flex-wrap items-baseline justify-between gap-2 mb-6">
        <h1 className="text-2xl font-bold text-[#E6EDEA]">Settings</h1>
        <Link href="/setup" className="text-sm text-[#34D399] hover:underline">
          Setup checklist →
        </Link>
      </div>

      {/* Belongs to the phone in hand, not the business, so it sits outside the form. */}
      <div className="mb-6">
        <DeviceSetup variant="settings" />
      </div>

      <form
        onSubmit={handleSubmit}
        className="bg-[#131A17] rounded-xl border border-[#232D28] p-6 sm:p-8 space-y-6"
      >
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

        {/* Kind of business */}
        <section>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-[#34D399] mb-3">
            Kind of business
          </h2>

          <label className={labelClass} htmlFor="vertical">
            What you run
          </label>
          <select
            id="vertical"
            value={vertical}
            onChange={(e) => setVertical(e.target.value)}
            className={inputClass}
          >
            {VERTICALS.map((v) => (
              <option key={v} value={v}>
                {v}
              </option>
            ))}
          </select>
          <p className="mt-2 text-xs text-[#8A9791] leading-relaxed">
            This sets the menu. A <span className="text-[#E6EDEA]">Sports Turf</span> gets
            Bookings up front and leaves out the gym-only screens (check-in, assessments,
            churn alerts). Nothing is deleted — every screen still opens by its address.
          </p>

          {vertical !== "Sports Turf" && vertical !== PROPS_VERTICAL && (
            <label className="mt-4 flex items-start gap-3 cursor-pointer">
              <input
                type="checkbox"
                checked={facility_bookings_enabled}
                onChange={(e) => setBookingsEnabled(e.target.checked)}
                className="mt-0.5 w-4 h-4 accent-[#34D399]"
              />
              <span>
                <span className="block text-sm text-[#E6EDEA]">Take slot bookings too</span>
                <span className="block text-xs text-[#8A9791]">
                  For a court, a turf or a room you rent by the hour alongside memberships.
                </span>
              </span>
            </label>
          )}

          {(vertical === "Sports Turf" || facility_bookings_enabled) && (
            <div className="mt-4 grid grid-cols-2 gap-3">
              <div>
                <label className={labelClass} htmlFor="facility_term_singular">
                  You call one a
                </label>
                <input
                  id="facility_term_singular"
                  value={facility_term_singular}
                  onChange={(e) => setFacilitySingular(e.target.value)}
                  placeholder="Turf"
                  className={inputClass}
                />
              </div>
              <div>
                <label className={labelClass} htmlFor="facility_term_plural">
                  And several
                </label>
                <input
                  id="facility_term_plural"
                  value={facility_term_plural}
                  onChange={(e) => setFacilityPlural(e.target.value)}
                  placeholder="Turfs"
                  className={inputClass}
                />
              </div>
              <label className="col-span-2 flex items-start gap-3 cursor-pointer">
                <input
                  type="checkbox"
                  checked={booking_prices_include_tax}
                  onChange={(e) => setBookingTaxInside(e.target.checked)}
                  className="mt-0.5 w-4 h-4 accent-[#34D399]"
                />
                <span>
                  <span className="block text-sm text-[#E6EDEA]">
                    Booking prices already include GST
                  </span>
                  <span className="block text-xs text-[#8A9791]">
                    On: a ₹1,200 slot costs the customer ₹1,200 and the GST is worked out
                    from inside it. Off: GST is added on top. Makes no difference if the
                    business is not GST-registered.
                  </span>
                </span>
              </label>
            </div>
          )}
          {vertical === "Sports Turf" && (
            <label className="mt-4 flex items-start gap-3 cursor-pointer">
              <input
                type="checkbox"
                checked={memberships_enabled}
                onChange={(e) => setMembershipsEnabled(e.target.checked)}
                className="mt-0.5 w-4 h-4 accent-[#34D399]"
              />
              <span>
                <span className="block text-sm text-[#E6EDEA]">
                  We also sell memberships or run coaching
                </span>
                <span className="block text-xs text-[#8A9791]">
                  Adds members, plans, monthly fees, renewals, classes and coaches to the menu.
                  Leave it off if you only rent out slots.
                </span>
              </span>
            </label>
          )}

          <label className="mt-4 flex items-start gap-3 cursor-pointer">
            <input
              type="checkbox"
              checked={shop_enabled}
              onChange={(e) => setShopEnabled(e.target.checked)}
              className="mt-0.5 w-4 h-4 accent-[#34D399]"
            />
            <span>
              <span className="block text-sm text-[#E6EDEA]">Sell drinks and snacks</span>
              <span className="block text-xs text-[#8A9791]">
                Adds a Shop: a counter for quick sales, stock in, and a count for a fridge or
                vending machine nobody stands at. Supplements and shakes work the same way.
              </span>
            </span>
          </label>
        </section>

        <hr className="border-[#232D28]" />

        {/* Accounting */}
        <section>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-[#34D399] mb-3">
            Accounting
          </h2>

          <label className={labelClass}>
            Accounting Method <span className="text-[#F87171]">*</span>
          </label>
          <select
            required
            value={accounting_method}
            onChange={(e) => setAccountingMethod(e.target.value as AccountingMethod)}
            className={inputClass}
          >
            <option value="Cash">Cash basis</option>
            <option value="Accrual">Accrual basis</option>
          </select>

          <div className="mt-3 space-y-2 text-xs text-[#8A9791] leading-relaxed">
            <p>
              <span className="text-[#E6EDEA] font-medium">Cash basis</span> — income is
              recorded when the subscription is <em>paid</em>. Aligns with Profit First.
              Allowed for proprietorships and small businesses under IT Act s.145.
            </p>
            <p>
              <span className="text-[#E6EDEA] font-medium">Accrual basis</span> — income
              is recorded for the month the subscription is <em>for</em>, regardless of
              when collected. Required for most Pvt Ltds and partnerships under Companies
              Act 2013.
            </p>
            <p className="text-[#F87171]">
              Once chosen, the same method must be used consistently year-over-year for
              tax filing.
            </p>
          </div>
        </section>

        <hr className="border-[#232D28]" />

        {showMembership && (
          <>
        {/* Member Naming */}
        <section>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-[#34D399] mb-3">
            Member Naming
          </h2>

          <label className={labelClass}>
            Member ID Prefix <span className="text-[#F87171]">*</span>
          </label>
          <input
            type="text"
            required
            value={member_id_prefix}
            onChange={(e) => setMemberIdPrefix(e.target.value)}
            placeholder="MEM-"
            className={inputClass}
          />
          <p className="mt-2 text-xs text-[#8A9791]">
            New members will be named {member_id_prefix || "PREFIX"}0001, {member_id_prefix || "PREFIX"}0002, …
          </p>
        </section>

        <hr className="border-[#232D28]" />

        {/* Coach Commissions */}
        <section>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-[#34D399] mb-3">
            Coach Commissions
          </h2>

          <label className={labelClass}>Percentage Commission Basis</label>
          <select
            value={commission_percentage_basis}
            onChange={(e) =>
              setCommissionBasis(e.target.value as CommissionPercentageBasis)
            }
            className={inputClass}
          >
            <option value="Assigned Member Revenue">Assigned member revenue</option>
            <option value="All Gym Revenue">All gym revenue</option>
          </select>
          <p className="mt-2 text-xs text-[#8A9791] leading-relaxed">
            What a coach&apos;s <span className="text-[#E6EDEA] font-medium">Percentage</span>{" "}
            commission is charged against. <span className="text-[#E6EDEA] font-medium">Per
            Member</span> always uses the count of active members assigned to the coach;{" "}
            <span className="text-[#E6EDEA] font-medium">Fixed</span> is a flat amount.
          </p>

          <div className="mt-4 flex items-center gap-2">
            <input
              type="checkbox"
              id="commission_post_to_ledger"
              checked={commission_post_to_ledger}
              onChange={(e) => setCommissionPost(e.target.checked)}
              className="w-4 h-4 rounded accent-[#34D399] cursor-pointer"
            />
            <label htmlFor="commission_post_to_ledger" className="text-sm text-[#E6EDEA]">
              Post commission runs to the ledger
            </label>
          </div>
          <p className="mt-2 text-xs text-[#8A9791] leading-relaxed">
            When on, approving a commission run posts a balanced Journal Entry (debit Coach
            Commission Expense, credit Coach Commissions Payable). When off, runs are
            recorded for reference only. Provision the accounts from the Commissions page.
          </p>
        </section>

        <hr className="border-[#232D28]" />

          </>
        )}

        {/* Profit First per branch — Stage 10.6 */}
        <section>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-[#34D399] mb-3">
            Profit First
          </h2>
          <div className="flex items-center gap-2">
            <input
              type="checkbox"
              id="pf_per_branch"
              checked={pf_per_branch}
              onChange={(e) => setPfPerBranch(e.target.checked)}
              className="w-4 h-4 rounded accent-[#34D399] cursor-pointer"
            />
            <label htmlFor="pf_per_branch" className="text-sm text-[#E6EDEA]">
              Show Profit First per branch
            </label>
          </div>
          <p className="mt-2 text-xs text-[#8A9791] leading-relaxed">
            Off: one Profit First picture for the whole gym. On: it follows the branch picked at
            the top, and branch managers see their own branch&apos;s. Setting money aside (sweeps)
            stays whole-gym either way.
          </p>
        </section>

        <hr className="border-[#232D28]" />

        {showMembership && (
          <>
        {/* Discounts — DS-5 */}
        <section>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-[#34D399] mb-3">
            Discounts
          </h2>

          <label className={labelClass}>Front Desk May Give Up To (%)</label>
          <input
            type="number"
            min="0"
            max="100"
            step="1"
            value={max_discount_percent}
            onChange={(e) => setMaxDiscount(e.target.value)}
            className={inputClass}
          />
          <p className="mt-2 text-xs text-[#8A9791] leading-relaxed">
            The most a staff member may discount on their own. A flat amount counts as its
            share of the member&rsquo;s price, so ₹400 off ₹1,000 is 40% and needs you. You
            are never capped.
          </p>

          <div className="mt-4 flex items-center gap-2">
            <input
              type="checkbox"
              id="complimentary_requires_owner"
              checked={complimentary_requires_owner}
              onChange={(e) => setCompOwnerOnly(e.target.checked)}
              className="w-4 h-4 rounded accent-[#34D399] cursor-pointer"
            />
            <label htmlFor="complimentary_requires_owner" className="text-sm text-[#E6EDEA]">
              Only I can give a free membership
            </label>
          </div>

          <label className={`${labelClass} mt-4`}>Owner PIN</label>
          <input
            type="password"
            value={owner_approval_pin}
            onChange={(e) => setOwnerPin(e.target.value)}
            placeholder="Leave blank to keep the current PIN"
            autoComplete="new-password"
            className={inputClass}
          />
          <p className="mt-2 text-xs text-[#8A9791] leading-relaxed">
            Lets you approve a bigger discount at the desk without logging in: staff enter
            the discount, you type this PIN, and it applies to that one member at that one
            size. With no PIN set, anything over the limit simply cannot be given by staff.
          </p>
        </section>

        <hr className="border-[#232D28]" />

        {/* Renewals */}
        <section>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-[#34D399] mb-3">
            Renewals
          </h2>

          <label className={labelClass}>Renewal Reminder Days</label>
          <input
            type="number"
            min="1"
            value={renewal_reminder_days}
            onChange={(e) => setRenewalDays(e.target.value)}
            placeholder="7"
            className={inputClass}
          />
          <p className="mt-2 text-xs text-[#8A9791]">
            A membership is flagged on the Renewals list when its next renewal falls within
            this many days.
          </p>

          <div className="mt-4 flex items-center gap-2">
            <input
              type="checkbox"
              id="renewal_reminders_enabled"
              checked={renewal_reminders_enabled}
              onChange={(e) => setRenewalEnabled(e.target.checked)}
              className="w-4 h-4 rounded accent-[#34D399] cursor-pointer"
            />
            <label htmlFor="renewal_reminders_enabled" className="text-sm text-[#E6EDEA]">
              Daily in-app renewal reminder
            </label>
          </div>
          <p className="mt-2 text-xs text-[#8A9791]">
            Raises an in-app notification each day listing memberships due within the
            window. No email or SMS is sent.
          </p>
        </section>

        <hr className="border-[#232D28]" />

        {/* Classes */}
        <section>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-[#34D399] mb-3">
            Classes
          </h2>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className={labelClass}>Term (singular)</label>
              <input
                type="text"
                value={class_term_singular}
                onChange={(e) => setClassSingular(e.target.value)}
                placeholder="Class"
                className={inputClass}
              />
            </div>
            <div>
              <label className={labelClass}>Term (plural)</label>
              <input
                type="text"
                value={class_term_plural}
                onChange={(e) => setClassPlural(e.target.value)}
                placeholder="Classes"
                className={inputClass}
              />
            </div>
          </div>
          <p className="mt-2 text-xs text-[#8A9791]">
            What your gym calls a session — e.g. <span className="text-[#E6EDEA]">Batch / Batches</span>.
            Used as the label across the app.
          </p>

          <div className="mt-4 flex items-center gap-2">
            <input
              type="checkbox"
              id="class_auto_generate"
              checked={class_auto_generate}
              onChange={(e) => setClassAuto(e.target.checked)}
              className="w-4 h-4 rounded accent-[#34D399] cursor-pointer"
            />
            <label htmlFor="class_auto_generate" className="text-sm text-[#E6EDEA]">
              Auto-generate recurring classes daily
            </label>
          </div>

          <div className="mt-4 max-w-xs">
            <label className={labelClass}>Schedule Horizon (days)</label>
            <input
              type="number"
              min="1"
              value={class_schedule_horizon_days}
              onChange={(e) => setClassHorizon(e.target.value)}
              placeholder="14"
              className={inputClass}
            />
            <p className="mt-2 text-xs text-[#8A9791]">
              How many days ahead recurring sessions are kept created.
            </p>
          </div>
        </section>

        <hr className="border-[#232D28]" />

        {/* Check-in & Attendance — OP-1 */}
        <section>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-[#34D399] mb-3">
            Check-in &amp; Attendance
          </h2>

          <div className="max-w-xs">
            <label className={labelClass}>Absence Alert Days</label>
            <input
              type="number"
              min="1"
              value={absence_alert_days}
              onChange={(e) => setAbsenceDays(e.target.value)}
              placeholder="14"
              className={inputClass}
            />
          </div>
          <p className="mt-2 text-xs text-[#8A9791]">
            An active member lands on the Churn Risk list when they have not checked in —
            at the desk or into a class — for this many days.
          </p>

          <div className="mt-4 flex items-center gap-2">
            <input
              type="checkbox"
              id="absence_alerts_enabled"
              checked={absence_alerts_enabled}
              onChange={(e) => setAbsenceEnabled(e.target.checked)}
              className="w-4 h-4 rounded accent-[#34D399] cursor-pointer"
            />
            <label htmlFor="absence_alerts_enabled" className="text-sm text-[#E6EDEA]">
              Daily in-app absence alert
            </label>
          </div>
          <p className="mt-2 text-xs text-[#8A9791]">
            Raises an in-app notification each day listing members past the window. No
            email or SMS is sent.
          </p>
        </section>

        <hr className="border-[#232D28]" />

        {/* Enquiries — OP-2 */}
        <section>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-[#34D399] mb-3">
            Enquiries
          </h2>

          <div className="flex items-center gap-2">
            <input
              type="checkbox"
              id="followup_reminders_enabled"
              checked={followup_reminders_enabled}
              onChange={(e) => setFollowupEnabled(e.target.checked)}
              className="w-4 h-4 rounded accent-[#34D399] cursor-pointer"
            />
            <label htmlFor="followup_reminders_enabled" className="text-sm text-[#E6EDEA]">
              Daily in-app follow-up reminder
            </label>
          </div>
          <p className="mt-2 text-xs text-[#8A9791]">
            Raises an in-app notification each day listing enquiry follow-ups that are due
            or overdue. No email or SMS is sent.
          </p>
        </section>

        <hr className="border-[#232D28]" />

        {/* Cancellations — OP-3 */}
        <section>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-[#34D399] mb-3">
            Cancellations
          </h2>

          <label className={labelClass}>Refund on Cancellation</label>
          <select
            value={cancellation_refund_policy}
            onChange={(e) => setRefundPolicy(e.target.value as CancellationRefundPolicy)}
            className={inputClass}
          >
            <option value="No refund">No refund</option>
            <option value="Prorated unused days">Prorated unused days</option>
          </select>
          <p className="mt-2 text-xs text-[#8A9791] leading-relaxed">
            Your gym&rsquo;s policy for the unused part of an already-paid period when a
            membership is cancelled mid-cycle.{" "}
            <span className="text-[#E6EDEA] font-medium">Prorated</span> pays it back in
            cash — that path needs the owner and posts through the refund rails, so
            Profit First sees the money leave.
          </p>
        </section>

        <hr className="border-[#232D28]" />

        {/* Session Packs & Day Passes — OP-4 */}
        <section>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-[#34D399] mb-3">
            Session Packs &amp; Day Passes
          </h2>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className={labelClass}>Pack Expiry Alert Days</label>
              <input
                type="number"
                min="1"
                value={pack_expiry_alert_days}
                onChange={(e) => setPackAlertDays(e.target.value)}
                placeholder="7"
                className={inputClass}
              />
            </div>
            <div>
              <label className={labelClass}>Day Pass Price</label>
              <input
                type="number"
                min="0"
                value={day_pass_price}
                onChange={(e) => setDayPassPrice(e.target.value)}
                placeholder="0 = desk types the amount"
                className={inputClass}
              />
            </div>
          </div>
          <p className="mt-2 text-xs text-[#8A9791]">
            A pack is flagged when it expires within the window or has one session left.
            A day-pass price prefills the quick-sale screen.
          </p>

          <div className="mt-4 flex items-center gap-2">
            <input
              type="checkbox"
              id="pack_alerts_enabled"
              checked={pack_alerts_enabled}
              onChange={(e) => setPackAlertsEnabled(e.target.checked)}
              className="w-4 h-4 rounded accent-[#34D399] cursor-pointer"
            />
            <label htmlFor="pack_alerts_enabled" className="text-sm text-[#E6EDEA]">
              Daily in-app pack alert
            </label>
          </div>
        </section>

        <hr className="border-[#232D28]" />

        {/* Fitness Assessments — OP-5 */}
        <section>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-[#34D399] mb-3">
            Fitness Assessments
          </h2>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className={labelClass}>Re-assessment Interval (days)</label>
              <input
                type="number"
                min="1"
                value={assessment_interval_days}
                onChange={(e) => setAssessmentInterval(e.target.value)}
                placeholder="90"
                className={inputClass}
              />
            </div>
            <div>
              <label className={labelClass}>Assessment Due Window (days)</label>
              <input
                type="number"
                min="1"
                value={assessment_due_soon_days}
                onChange={(e) => setAssessmentDueWindow(e.target.value)}
                placeholder="7"
                className={inputClass}
              />
            </div>
          </div>
          <p className="mt-2 text-xs text-[#8A9791]">
            A new assessment&apos;s next-due date is set one interval ahead — the coach can
            override it on the day. A member appears on the Assessments list once that date
            falls inside the window.
          </p>

          <div className="mt-4 flex items-center gap-2">
            <input
              type="checkbox"
              id="assessment_reminders_enabled"
              checked={assessment_reminders_enabled}
              onChange={(e) => setAssessmentRemindersEnabled(e.target.checked)}
              className="w-4 h-4 rounded accent-[#34D399] cursor-pointer"
            />
            <label htmlFor="assessment_reminders_enabled" className="text-sm text-[#E6EDEA]">
              Daily in-app assessment reminder
            </label>
          </div>
        </section>

          </>
        )}

        <section className="bg-[#131A17] border border-[#232D28] rounded-xl p-5">
          <h2 className="text-sm font-semibold text-[#E6EDEA] mb-1">Collecting money</h2>
          <p className="text-xs text-[#8A9791] mb-4">
            When a member pays in parts, each part is its own promise to chase.
          </p>

          <div className="max-w-xs">
            <label htmlFor="dues_reminder_days" className={labelClass}>
              Remind me this many days ahead
            </label>
            <input
              type="number"
              id="dues_reminder_days"
              min={0}
              max={60}
              value={dues_reminder_days}
              onChange={(e) => setDuesReminderDays(e.target.value)}
              className={inputClass}
            />
          </div>
          <p className="mt-2 text-xs text-[#8A9791]">
            Anything already late is always included, however this is set.
          </p>

          <div className="mt-4 flex items-center gap-2">
            <input
              type="checkbox"
              id="dues_reminders_enabled"
              checked={dues_reminders_enabled}
              onChange={(e) => setDuesRemindersEnabled(e.target.checked)}
              className="w-4 h-4 rounded accent-[#34D399] cursor-pointer"
            />
            <label htmlFor="dues_reminders_enabled" className="text-sm text-[#E6EDEA]">
              Daily in-app reminder of money owed
            </label>
          </div>

          <div className="mt-4 flex items-center gap-2">
            <input
              type="checkbox"
              id="recurring_expenses_enabled"
              checked={recurring_expenses_enabled}
              onChange={(e) => setRecurringExpensesEnabled(e.target.checked)}
              className="w-4 h-4 rounded accent-[#34D399] cursor-pointer"
            />
            <label htmlFor="recurring_expenses_enabled" className="text-sm text-[#E6EDEA]">
              Raise repeating expenses automatically
            </label>
          </div>
          <p className="mt-2 text-xs text-[#8A9791]">
            Next period&apos;s copy of anything marked as repeating, added as a draft for
            you to check. Never posts to your accounts on its own.
          </p>
        </section>

        <div className="flex gap-3 pt-2">
          <button
            type="submit"
            disabled={submitting}
            className="bg-[#34D399] text-[#0B100E] font-semibold rounded-lg py-2.5 px-6 text-sm hover:bg-[#6EE7B7] disabled:opacity-50 transition-colors"
          >
            {submitting ? "Saving…" : "Save Settings"}
          </button>
        </div>
      </form>
    </div>
  );
}
