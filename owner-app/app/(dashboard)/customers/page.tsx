import CustomersView from "@/app/components/CustomersView";
import { getGymSettings } from "@/lib/frappe";
import { PROPS_VERTICAL } from "@/lib/nav";
import { getSession } from "@/lib/session";

export default async function CustomersPage() {
  const session = await getSession();
  const { vertical } = await getGymSettings(session.frappeCookies);
  return <CustomersView inSales={vertical === PROPS_VERTICAL} />;
}
