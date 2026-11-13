import { CycleTabs } from "@/components/cycle-tabs";

export default async function CycleLayout({
  children,
  params,
}: {
  children: React.ReactNode;
  params: Promise<{ cycleId: string }>;
}) {
  const { cycleId } = await params;
  return (
    <>
      <CycleTabs cycleId={cycleId} />
      {children}
    </>
  );
}
