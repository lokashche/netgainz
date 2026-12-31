import SaleStart from "@/app/components/SaleStart";

export default async function NewOrderPage({ searchParams }: { searchParams: Promise<{ from?: string }> }) {
  return <SaleStart kind="Order" from={(await searchParams).from} />;
}
