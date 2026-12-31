import { getSession } from "@/lib/session";
import { getAccess, getGymSettings } from "@/lib/frappe";
import { redirect } from "next/navigation";
import { PROPS_VERTICAL } from "@/lib/nav";
import { RoleProvider } from "@/lib/role";
import NavBar from "./NavBar";
import { RegisterServiceWorker } from "@/app/components/DeviceSetup";

export default async function DashboardLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const session = await getSession();
  if (!session.frappeCookies) redirect("/login");

  const [settings, { role, loginsOffered }] = await Promise.all([
    getGymSettings(session.frappeCookies),
    getAccess(session.frappeCookies),
  ]);

  return (
    <div className={`min-h-screen bg-[#0B100E] ${settings.vertical === PROPS_VERTICAL ? "ng-props" : ""}`}>
      {/* Reminders and the offline page: started once the owner is signed in. */}
      <RegisterServiceWorker />
      <NavBar
        fullName={session.fullName}
        classTermSingular={settings.class_term_singular ?? "Class"}
        classTermPlural={settings.class_term_plural ?? "Classes"}
        memberTermPlural={settings.member_term_plural ?? "Members"}
        facilityTermPlural={settings.facility_term_plural ?? "Turfs"}
        vertical={settings.vertical}
        role={role}
        bookingsEnabled={!!settings.facility_bookings_enabled}
        shopEnabled={!!settings.shop_enabled}
        membershipsEnabled={!!settings.memberships_enabled}
      />
      <main className="bg-[#0B100E] min-h-screen px-4 sm:px-6 lg:px-8 pt-6 pb-[calc(5rem+env(safe-area-inset-bottom))] md:pb-6 max-w-7xl mx-auto">
        <RoleProvider role={role} loginsOffered={loginsOffered}>
          {children}
        </RoleProvider>
      </main>
    </div>
  );
}
