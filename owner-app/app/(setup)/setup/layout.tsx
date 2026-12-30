import { redirect } from "next/navigation";
import SignOut from "./SignOut";
import { getSession } from "@/lib/session";

/** Setup stands on its own: the menus depend on what is chosen here. */
export default async function SetupLayout({ children }: { children: React.ReactNode }) {
  const session = await getSession();
  if (!session.frappeCookies) redirect("/login");
  return (
    <div className="ng-props min-h-dvh bg-[#0B100E] text-[#E6EDEA]">
      <header className="pt-[env(safe-area-inset-top)] shadow-[0_1px_0_#29352F]">
        <div className="max-w-2xl mx-auto h-14 px-4 flex items-center justify-between">
          <span className="font-bold text-lg tracking-[-0.01em]">
            NetGain<span className="text-[#34D399]">Z</span>
          </span>
          <SignOut />
        </div>
      </header>
      <main className="max-w-2xl mx-auto px-4 pt-6 pb-[calc(2.5rem+env(safe-area-inset-bottom))]">{children}</main>
    </div>
  );
}
