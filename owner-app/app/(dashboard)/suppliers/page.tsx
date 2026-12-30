import SuppliersView from "@/app/components/SuppliersView";
import PurchasesView from "@/app/components/PurchasesView";
import { getGymSettings } from "@/lib/frappe";
import { PROPS_VERTICAL } from "@/lib/nav";
import { getSession } from "@/lib/session";

export default async function SuppliersPage() {
  const session = await getSession();
  const { vertical } = await getGymSettings(session.frappeCookies);
  return vertical === PROPS_VERTICAL ? <PurchasesView start="suppliers" /> : <SuppliersView />;
}
