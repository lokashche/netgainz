"use client";

export default function SignOut() {
  return (
    <button
      type="button"
      className="ng-btn ng-btn-ghost"
      onClick={async () => {
        await fetch("/api/auth/logout", { method: "POST" });
        window.location.href = "/login";
      }}
    >
      Sign out
    </button>
  );
}
