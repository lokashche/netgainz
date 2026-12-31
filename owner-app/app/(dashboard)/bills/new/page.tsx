import SaleStart from "@/app/components/SaleStart";

export default async function NewBillPage({ searchParams }: { searchParams: Promise<{ from?: string }> }) {
  return <SaleStart kind="Invoice" from={(await searchParams).from} />;
}
