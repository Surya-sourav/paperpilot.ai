"use client";
import { CopilotKitProvider } from "@copilotkit/react-core/v2";
import { AGENT_ID } from "@/lib/api";

export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <CopilotKitProvider runtimeUrl="/api/copilotkit" agentId={AGENT_ID} useSingleEndpoint={false} enableInspector={false}>
      {children}
    </CopilotKitProvider>
  );
}
