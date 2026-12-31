import SaleStart from "@/app/components/SaleStart";

export default async function NewEstimatePage({ searchParams }: { searchParams: Promise<{ from?: string }> }) {
  return <SaleStart kind="Estimate" from={(await searchParams).from} />;
}
