"use client";

import { useState, SyntheticEvent } from "react";
import { useRouter } from "next/navigation";

/* v3 sign-in. On a phone it is just the form, in thumb reach. From tablet up the
   left half says what the product is for — the same three lines a new owner
   would otherwise have to be told. */

const POINTS = [
  {
    title: "Chase money without a spreadsheet",
    body: "Every unpaid payment in one queue, oldest first.",
  },
  {
    title: "See what you actually kept",
    body: "Owner's pay, tax, running costs and profit split the moment cash lands.",
  },
  {
    title: "Members, bookings and expenses together",
    body: "One record per customer, and real books underneath.",
  },
];

export default function LoginPage() {
  const router = useRouter();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: SyntheticEvent<HTMLFormElement>) {
    e.preventDefault();
    setError("");
    setLoading(true);

    const form = new FormData(e.currentTarget);
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        usr: form.get("usr"),
        pwd: form.get("pwd"),
      }),
    });

    setLoading(false);

    if (res.ok) {
      router.push("/dashboard");
    } else {
      const body = await res.json().catch(() => ({}));
      setError(body.error ?? "Login failed");
    }
  }

  return (
    <div className="min-h-dvh grid md:grid-cols-2 bg-[#0B100E] text-[#E6EDEA]">
      {/* What it is for — tablet and up */}
      <div className="hidden md:flex flex-col justify-between gap-10 p-10 lg:p-14 bg-[radial-gradient(90%_70%_at_30%_0%,#14241E_0%,#0B100E_70%)] border-r border-[#232D28]">
        <span className="font-bold text-[22px] tracking-[-0.01em]">
          NetGain<span className="text-[#34D399]">Z</span>
        </span>

        <div className="max-w-md">
          <span className="ng-tag ng-tag-on mb-5">Built on Profit First</span>
          <h1 className="text-[34px] lg:text-[40px] font-medium leading-[1.12] tracking-[-0.02em]">
            Know what you kept,
            <br />
            not just what you took.
          </h1>
          <p className="mt-4 text-[15px] leading-relaxed text-[#8A9791] max-w-sm">
            Customers, cash and the Profit First split in one place, on books your accountant
            will accept.
          </p>

          <ul className="mt-8 flex flex-col gap-5">
            {POINTS.map((p) => (
              <li key={p.title} className="flex gap-3.5">
                <span className="mt-1.5 w-[7px] h-[7px] flex-none rounded-full bg-[#34D399]" />
                <div>
                  <div className="text-[15px]">{p.title}</div>
                  <div className="text-[13px] text-[#8A9791] mt-0.5">{p.body}</div>
                </div>
              </li>
            ))}
          </ul>
        </div>

        <p className="text-xs text-[#5B6763]">Free and open source · AGPL-3.0</p>
      </div>

      {/* The form */}
      <div className="flex flex-col justify-center px-5 py-10 sm:px-10">
        <div className="w-full max-w-[380px] mx-auto">
          <div className="md:hidden mb-10">
            <span className="font-bold text-[26px] tracking-[-0.01em]">
              NetGain<span className="text-[#34D399]">Z</span>
            </span>
            <p className="mt-2 text-sm text-[#8A9791]">
              Know what you kept, not just what you took.
            </p>
          </div>

          <h2 className="text-2xl font-medium tracking-[-0.015em]">Sign in</h2>
          <p className="mt-1 text-[13px] text-[#8A9791]">to your business account</p>

          <form onSubmit={handleSubmit} className="mt-7 flex flex-col gap-5">
            <div>
              <label htmlFor="usr" className="ng-label">
                Email or username
              </label>
              <input
                id="usr"
                name="usr"
                type="text"
                required
                autoComplete="username"
                autoCapitalize="none"
                autoCorrect="off"
                spellCheck={false}
                className="ng-input !min-h-[48px]"
              />
            </div>

            <div>
              <label htmlFor="pwd" className="ng-label">
                Password
              </label>
              <input
                id="pwd"
                name="pwd"
                type="password"
                required
                autoComplete="current-password"
                className="ng-input !min-h-[48px]"
              />
            </div>

            {error && (
              <p role="alert" className="text-sm text-[#F87171]">
                {error}
              </p>
            )}

            <button
              type="submit"
              disabled={loading}
              className="ng-btn ng-btn-primary w-full !min-h-[48px] text-[15px]"
            >
              {loading ? "Signing in…" : "Sign in"}
            </button>
          </form>

          <p className="mt-6 text-xs text-[#8A9791] text-center">
            Trouble signing in? Ask the owner of the business for your login.
          </p>
        </div>
      </div>
    </div>
  );
}
