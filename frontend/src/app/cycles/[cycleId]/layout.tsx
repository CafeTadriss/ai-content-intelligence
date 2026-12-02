import { CycleTabs } from "@/components/cycle-tabs";
import { CycleWorkspaceHeader } from "@/components/cycle-workspace-header";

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
      <CycleWorkspaceHeader cycleId={cycleId} />
      <CycleTabs cycleId={cycleId} />
      {children}
    </>
  );
}
