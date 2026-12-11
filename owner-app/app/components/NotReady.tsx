import Link from "next/link";

/**
 * A whole screen whose server half is not there yet.
 *
 * It happens for a real reason: the app can be updated before the server is.
 * The owner gets a calm, complete answer — what this screen is for, that it is
 * coming, and a way back — instead of an error banner over dead buttons.
 */
export default function NotReady({ what, purpose }: { what: string; purpose: string }) {
  return (
    <div className="ng-card flex flex-col items-center gap-3 px-6 py-16 text-center">
      <span className="ng-tag">Coming with the next update</span>
      <div className="text-[17px] text-[#E6EDEA]">{what} isn&apos;t available yet</div>
      <p className="text-[13px] text-[#8A9791] max-w-[46ch] leading-relaxed">{purpose}</p>
      <Link href="/dashboard" className="ng-btn ng-btn-secondary mt-1">
        Back to home
      </Link>
    </div>
  );
}
