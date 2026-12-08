// CopilotKit runtime: the browser talks to this route, which forwards agent runs
// to the FastAPI AG-UI endpoint (BACKEND_URL/agent).
import { HttpAgent } from "@ag-ui/client";
import { CopilotRuntime, createCopilotRuntimeHandler } from "@copilotkit/runtime/v2";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

let handler: ((req: Request) => Response | Promise<Response>) | null = null;

function getHandler() {
  if (!handler) {
    const backend = (process.env.BACKEND_URL || "http://localhost:8000").replace(/\/$/, "");
    const copilotRuntime = new CopilotRuntime({
      agents: { paperpilot: new HttpAgent({ url: `${backend}/agent` }) },
    });
    handler = createCopilotRuntimeHandler({ runtime: copilotRuntime, basePath: "/api/copilotkit" });
  }
  return handler;
}

const handle = (req: Request) => getHandler()(req);
export { handle as GET, handle as POST, handle as PATCH, handle as DELETE };
